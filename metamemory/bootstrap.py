"""组合根（豁免五段签名）：装配框架 → 注册容器 → 装载流程 → serve。

lite 档：SQLite 持久化数据面（三分离·数据侧，var/ 目录）+ 内嵌执行器；
full 档替换槽位实现（PG 派发/RLS），接口不变。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from metamemory_framework.adapters.inference import load_provider
from metamemory_framework.engine.executor import GraphExecutor
from metamemory_framework.engine.graph import pipeline_from_dict, validate_graph
from metamemory_framework.registry.registry import REGISTRY

# 注册核心层步骤（import 即注册：unified_method 装饰器副作用）
from metamemory.ingest import (  # noqa: F401,E402
    consolidate,
    embedding,
    entity,
    extract,
    fastpath,
    organize,
    steps,
)
from metamemory.protocol import arbiter, facade, governance, intents  # noqa: F401,E402
from metamemory.protocol.audit import AuditLog  # noqa: E402
from metamemory.protocol.metering import MeteringLedger  # noqa: E402
from metamemory.query import express, fusion, recall  # noqa: F401,E402
from metamemory.config import MetaMemoryConfig, load_config  # noqa: E402
from metamemory.protocol.authorization import AuthzRegistry  # noqa: E402
from metamemory.protocol.facade import protocol_add, protocol_search  # noqa: E402

FLOWS_DIR = Path(__file__).parent / "flows" / "core"


def load_flows() -> dict:
    flows = {}
    for path in sorted(FLOWS_DIR.glob("*.json")):
        flows[path.stem] = pipeline_from_dict(json.loads(path.read_text(encoding="utf-8")))
    return flows


def build_composition(profile: str | None = None, config: MetaMemoryConfig | None = None,
                      db_path: str | None = None) -> dict:
    """装配组合根：lite 档单进程全闭环（US-8）。

    三分离接线：数据落 SQLite（db_path 可覆盖，测试传 ':memory:'）；框架槽位
    （journal/queue/call_cache/fts/graph/vector/objects）与核心仓储共享同一 SqliteDb；
    通知三路扇出（advance 落库 / progress 进程内 / webhook 按配置）。
    """
    cfg = config or load_config()
    if profile is not None:
        cfg.profile = profile
    from metamemory.domain.persist import PersistentMemoryStore
    from metamemory_framework.notify.notify import (
        NotifyFanout,
        OutboxNotifier,
        ProgressBus,
        WebhookDispatcher,
    )
    from metamemory_framework.queue.dispatch import SqliteTaskJournal
    from metamemory_framework.stores.sqlite_impl import (
        FsObjectStore,
        SqliteCallCache,
        SqliteDb,
        SqliteFullTextStore,
        SqliteGraphStore,
        SqliteLockStore,
        SqliteTaskQueue,
        SqliteVectorStore,
    )

    if db_path is None:
        db_path = str(cfg.storage.resolve_data_dir() / cfg.storage.db_filename)
    db = SqliteDb(db_path)  # 框架表；核心表由 PersistentMemoryStore 增量装载
    store = PersistentMemoryStore(db)
    progress_bus = ProgressBus()
    notify_cfg = cfg.to_dict().get("notify", {})
    webhook = WebhookDispatcher(db, url=notify_cfg.get("webhook_url", ""),
                                secret=notify_cfg.get("webhook_secret", ""),
                                max_attempts=int(notify_cfg.get("webhook_max_attempts", 5)),
                                timeout_seconds=int(notify_cfg.get("webhook_timeout_seconds", 10)))
    from metamemory.protocol.governance import ConfirmationSigner

    outbox = OutboxNotifier(db)
    engine = GraphExecutor(REGISTRY, journal=SqliteTaskJournal(db),
                           notify=NotifyFanout(progress_bus, outbox, webhook),
                           flow_provider=_flow_provider(cfg))
    from metamemory_framework.queue.worker import TaskWorker
    from metamemory_framework.security.keys import ApiKeyStore

    def _worker_context(record: dict):
        from api.app import build_context as _build_api_context
        from metamemory_framework.security.context import make_tenant as _mk

        tenant = _mk(record.get("tenant_id") or "t_system",
                     record.get("tenant_id") or "d_system", "worker")
        context = _build_api_context(_composition_ref[0], tenant)
        context.config = record.get("config_snapshot") or context.config
        return context, tenant

    otel_cfg = cfg.to_dict().get("otel", {})
    exporter = None
    if otel_cfg.get("endpoint"):
        from metamemory_framework.observe.otel import OtlpSpanExporter

        exporter = OtlpSpanExporter(otel_cfg["endpoint"],
                                    service_name=otel_cfg.get("service_name", "metamemory"))
    sched_cfg = cfg.to_dict().get("scheduler", {})
    _composition_ref: list = [None]
    composition = {
        "audit": AuditLog(db),
        "metering": MeteringLedger(db),
        "confirm_signer": ConfirmationSigner(db),
        "keys": ApiKeyStore(db),
        "worker": None,
        "profile": cfg.profile,
        "db": db,
        "store": store,
        "authz": AuthzRegistry(store),
        "engine": engine,
        "inference": load_provider(cfg.to_dict()["inference"]),
        "call_cache": SqliteCallCache(db),
        "journal": engine.journal,
        "notify": {"bus": progress_bus, "outbox": outbox, "webhook": webhook},
        "otel_exporter": exporter,
        "queue": SqliteTaskQueue(db),
        "fts": SqliteFullTextStore(db),
        "graph_store": SqliteGraphStore(db),
        "vector_store": SqliteVectorStore(db),
        "lock_store": SqliteLockStore(db),
        "object_store": FsObjectStore(cfg.storage.resolve_data_dir() / "objects"),
        "flows": load_flows(),
        "registry": REGISTRY,
        "protocol": {"add": protocol_add, "search": protocol_search},
        "config": cfg.to_dict(),
        "db_path": db_path,
    }
    _composition_ref[0] = composition
    composition["worker"] = TaskWorker(
        engine, engine.journal, context_factory=_worker_context, outbox=outbox,
        exporter=exporter,
        schedules=sched_cfg.get("jobs", []) if sched_cfg.get("enabled") else [],
        flows=load_flows(), audit=composition.get("audit"))
    return composition


def _flow_provider(cfg: MetaMemoryConfig):
    """(name, version) → Pipeline：崩溃恢复时按日志记录重建流程对象。"""
    flows = load_flows()

    def provider(name: str, version: int):
        pipeline = flows.get(name)
        if pipeline is not None and pipeline.version == version:
            return pipeline
        return pipeline  # 版本不一致时回退当前版（流水版本升级的恢复语义，记审计）
        # 严格版：version 不匹配返回 None（任务挂起待人裁）——S2 治理切片引入

    return provider


def validate_flows(composition: dict) -> dict:
    """编译期校验（ingest 随注册步骤过注册检查；S1/S2 流程仅结构校验）。"""
    results = {}
    for name, pipeline in composition["flows"].items():
        out: dict = {}
        validate_graph({"pipeline": pipeline}, out, None, None, _Quiet(), _QuietEvo())
        results[name] = out
    return results


class _Quiet:
    def enter(self, *a, **k) -> None: ...

    def exit(self, *a, **k) -> None: ...

    def log(self, *a, **k) -> None: ...

    def counter(self, *a, **k) -> None: ...

    def gauge(self, *a, **k) -> None: ...

    def mark(self, *a, **k) -> None: ...


class _QuietEvo:
    ok = True
    reason_code = None
    reason = None
    retryable = False
    suggestions: list = []
    cause: list = []


def backup_database(composition: dict, target_dir: str | None = None) -> Path:
    """备份（安全基线·备份演练）：SQLite backup API 生成在线一致快照，落数据目录 backups/。

    密钥与数据分离（KEK 在 var/keys/）——备份含密文不含 KEK；恢复需同一 KEK。
    """
    import sqlite3
    import time as _time

    db_path = Path(composition["db_path"])
    if str(db_path) == ":memory:":
        raise ValueError(":memory: 实例无落盘可备份")
    backup_root = Path(target_dir) if target_dir else db_path.parent / "backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    target = backup_root / f"metamemory-{_time.strftime('%Y%m%d-%H%M%S')}.db"
    source: sqlite3.Connection = composition["db"].conn()
    with sqlite3.connect(target) as destination:
        source.backup(destination)
    composition.get("audit") and composition["audit"].append(
        "system", "backup.created", str(target), detail={"source": str(db_path)})
    return target


def main() -> None:  # pragma: no cover
    import argparse

    parser = argparse.ArgumentParser(description="MetaMemory 组合根")
    parser.add_argument("--backup", action="store_true", help="生成在线一致性备份后退出")
    args = parser.parse_args()
    composition = build_composition()
    if args.backup:
        target = backup_database(composition)
        print(f"备份完成: {target}（密文快照，恢复需同一 KEK）")
        return
    composition["worker"].start()  # 受理 202 语义的执行侧（lite 单 worker）
    results = validate_flows(composition)
    for name, result in results.items():
        print(f"flow {name}: {'ok' if result.get('ok') else result.get('errors')}")
    try:
        from api.app import create_app

        app = create_app(composition)
        if app is not None:
            import uvicorn

            uvicorn.run(app, host="127.0.0.1", port=8000)
            return
    except ImportError:
        pass
    print("fastapi 未安装：lite 内嵌模式（组合根装配完成，协议面见 _06/01）")


if __name__ == "__main__":
    main()
