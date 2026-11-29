"""真实组件测试环境；所有配置/数据库/对象均在每个用例的临时目录中。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CODE_ROOT.parent
for path in (str(CODE_ROOT / "src"), str(CODE_ROOT), str(REPO_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from metamemory.config import MetaMemoryConfig, StorageConfig  # noqa: E402
from metamemory.memory.domain.persist import PersistentMemoryStore  # noqa: E402
from metamemory.memory.protocol.authorization import AuthzRegistry  # noqa: E402
from metamemory_framework.container.types import Context, Evolution, TenantCtx  # noqa: E402
from metamemory_framework.observe.metrics import MetricsImpl  # noqa: E402


def make_tenant() -> TenantCtx:
    return TenantCtx(tenant_id="t1", domain_id="d1", actor="alice", trace_id="1" * 32)


# 统一 PG 内核（v1.1）：MM_TEST_DB=pg 时集成夹具走真实 PostgreSQL。
PG_MODE = os.environ.get("MM_TEST_DB", "pg" if os.environ.get("MM_TEST_POSTGRES_DSN") else "sqlite") == "pg"


def skip_on_pg(reason="SQLite 专属行为测试：PG 语义由 PG 套件与 PG 变体覆盖"):
    """类/方法装饰器：统一 PG 模式下显式跳过 SQLite 专属行为测试（不伪装成功）。"""
    return unittest.skipIf(PG_MODE, reason)


from contextlib import contextmanager  # noqa: E402


@contextmanager
def tenant_scope(ctx: TenantCtx):
    """夹具种子上下文：RLS 活性档下以指定租户身份直写数据面（进出恢复原租户）。"""
    from metamemory_framework.security.context import get_tenant, set_tenant

    previous = get_tenant()
    set_tenant(ctx)
    try:
        yield ctx
    finally:
        set_tenant(previous) if previous is not None else None


def make_context(store=None, deps: dict | None = None) -> Context:
    store = store if store is not None else PersistentMemoryStore(":memory:")
    base = {"store": store, "authz": AuthzRegistry(store)}
    base.update(deps or {})
    return Context(deps=base, config={})


def make_session(store=None, deps=None):
    return make_context(store, deps), make_tenant(), MetricsImpl(), Evolution()


class IntegrationCase(unittest.TestCase):
    def setUp(self):
        import bootstrap
        from api.app import build_context

        self._tmp = tempfile.TemporaryDirectory(prefix="metamemory-test-")
        self.addCleanup(self._tmp.cleanup)
        cfg = self.make_config(self._tmp.name)
        self.composition = bootstrap.build_composition(config=cfg)
        self.addCleanup(bootstrap.close_composition, self.composition)
        self.tenant = make_tenant()
        from metamemory_framework.security.context import set_tenant

        set_tenant(self.tenant)  # chg-011 R4：PG 档 RLS 依赖 contextvar 租户上下文（夹具直写同样受约束）
        self.context = build_context(self.composition, self.tenant)
        self.metrics = self.composition["console_metrics"]
        self.evolution = Evolution()
        self.store = self.composition["store"]

    def make_config(self, data_dir):
        # 统一 PG 内核（v1.1）：MM_TEST_POSTGRES_DSN + MM_TEST_DB=pg 时，全部集成夹具
        # 走真实 PostgreSQL（per-test 一次性库）；缺省 SQLite（:memory: 快速单测）。
        server = os.environ.get("MM_TEST_POSTGRES_DSN")
        if server and os.environ.get("MM_TEST_DB", "pg" if server else "sqlite") == "pg":
            from postgres_support import make_pg_config

            cfg, remove = make_pg_config(server, data_dir)
            self.addCleanup(remove)
            return cfg
        return MetaMemoryConfig(storage=StorageConfig(data_dir=data_dir))

    def call(self, method, payload):
        output = {}
        self.evolution = Evolution()
        ok = method(payload, output, self.context, self.tenant, self.metrics, self.evolution)
        return ok, output

    def document_event(self, suffix=""):
        import uuid

        return {
            "source_uri": "repo://README.md/" + suffix + uuid.uuid4().hex,
            "content": (REPO_ROOT / "README.md").read_text(encoding="utf-8"),
            "actor": self.tenant.actor,
            "occurred_at": "2026-11-07T00:00:00+08:00",
        }

    def seed_entry(self):
        """通过真实写路径录入文档中的明示命题；不替换任何模型或存储方法。"""
        from metamemory.memory.domain.models import MemoryEntry
        from metamemory.memory.ingest.fastpath import fastpath_store

        event = self.document_event()
        ok, result = self.call(fastpath_store, {"event": event})
        self.assertTrue(ok)
        text = next(line for line in event["content"].splitlines() if line.startswith("MetaMemory"))
        start = event["content"].index(text)
        entry = MemoryEntry(
            entry_id=self.store.next_id("mem"),
            tenant_id=self.tenant.tenant_id,
            domain_id=self.tenant.domain_id,
            subject="MetaMemory",
            predicate="description",
            object_value=text,
            entry_type="fact",
            valid_from=event["occurred_at"],
            anchor_episode=result["episode_id"],
            anchor_span=(start, start + len(text)),
            source_level="S1",
            confidence=1.0,
            visibility="L1",
        )
        self.store.add_entry(entry)
        self.composition["fts"].index("entries", entry.entry_id, text)
        return entry


class HttpIntegrationCase(IntegrationCase):
    def setUp(self):
        super().setUp()
        import socket
        import threading
        import time

        try:
            import uvicorn

            from api.app import create_app
        except ImportError:
            self.skipTest("真实 HTTP 测试需要 api 可选依赖")
        self.api_key = self.composition["keys"].create("t1", "d1", "alice", role="admin")
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.composition), log_level="error"))
        thread = threading.Thread(target=self.server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()

        def shutdown():
            self.server.should_exit = True
            thread.join(timeout=5)
            listener.close()

        self.addCleanup(shutdown)
        deadline = time.monotonic() + 5
        while not self.server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(self.server.started, "HTTP 服务未成功启动")
        self.base = f"http://127.0.0.1:{port}"

    def request(self, path, body=None, headers=None):
        import json
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                **({"Authorization": "Bearer " + self.api_key} if headers is None else headers),
            },
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            response = opener.open(request, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            data = response.read()
            media_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            is_json_document = media_type == "application/json" or media_type.endswith("+json")
            result = json.loads(data) if is_json_document else data.decode()
            return response.status, result
