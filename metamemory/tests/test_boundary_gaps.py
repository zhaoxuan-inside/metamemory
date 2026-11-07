"""档位边界缺口消解验收：实体统一三态 / OAuth2+PKCE / OTel 导出 / schedules 定时任务。"""
import base64
import hashlib
import json
import secrets
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import bootstrap  # noqa: F401  sys.path 引导 + 步骤注册
from common import make_tenant  # noqa: F401
from metamemory.config import MetaMemoryConfig, SchedulerConfig, StorageConfig
from metamemory_framework.container.types import Context, Evolution
from metamemory_framework.observe.metrics import MetricsImpl
from metamemory_framework.security.context import set_tenant


class _FakeProvider:
    """测试替身：extract/nli 全能力（语义见 common.fake_nli_verdict；评测工件）。"""

    def complete(self, request: dict) -> dict:
        from common import fake_nli_verdict

        if request.get("task") == "nli":
            return {"text": '{"verdict": "%s", "confidence": 0.9}' %
                    fake_nli_verdict(request.get("prompt", "")), "tokens": 5}
        body = request.get("prompt", "").split("段落：\n", 1)[-1]
        return {"atoms": [{"text": line, "subject": line.split("：")[-1].split("，")[0],
                           "predicate": "mentioned", "quote": line, "entry_type": "fact"}
                          for line in body.split("\n") if line.strip()], "tokens": 20}


class EntityTestBase(unittest.TestCase):
    def setUp(self):
        self.composition = bootstrap.build_composition(
            config=MetaMemoryConfig(storage=StorageConfig(data_dir=tempfile.mkdtemp())),
            db_path=":memory:")
        self.composition["inference"] = _FakeProvider()
        self.store = self.composition["store"]
        set_tenant(make_tenant())


class TestEntityResolution(EntityTestBase):
    def _add(self, uri: str, content: str, subject: str):
        from metamemory.domain.models import MemoryEntry

        entry = MemoryEntry(entry_id=self.store.next_id("mem"), tenant_id="t1", domain_id="d1",
                            subject=subject, predicate="mentioned", object_value=content,
                            entry_type="fact", valid_from="2026-09-27T10:00:00+08:00",
                            anchor_episode="ep_x")
        self.store.add_entry(entry)
        return entry

    def _resolve(self, entry_ids: list[str]):
        from metamemory.ingest.entity import resolve_entities

        ctx = Context(deps={"store": self.store, "audit": self.composition["audit"]},
                      config=self.composition["config"])
        out: dict = {}
        resolve_entities({"entry_ids": entry_ids}, out, ctx, make_tenant(), MetricsImpl(), Evolution())
        return out

    def test_three_states_match_new_abstain(self):
        """ADR-003 #3：new（首现）/ match（复用别名）/ abstain（歧义→按原语新建+审计）。"""
        e1 = self._add("u://1", "张三的内容", "张三")
        out1 = self._resolve([e1.entry_id])           # new
        self.assertEqual(out1["entities_created"], 1)
        e2 = self._add("u://2", "张三的更多内容", "张三")
        out2 = self._resolve([e2.entry_id])           # match（别名复用）
        self.assertEqual(out2["entities_matched"], 1)
        self.assertEqual(e1.entity_id, e2.entity_id)  # 同实体
        # 歧义：手工注入同名别名指向两个实体 → abstain=新建（保守不合并）
        from metamemory.domain.models import Entity

        dup = Entity(entity_id=self.store.next_id("ent"), tenant_id="t1",
                     canonical_name="张三（另一来源）")
        self.store.save_entity(dup)
        self.store.link_alias(dup, "张三")
        e3 = self._add("u://3", "张三又出现了", "张三")
        out3 = self._resolve([e3.entry_id])           # abstain → 新建
        self.assertEqual(out3["entities_abstained"], 1)
        self.assertNotEqual(e3.entity_id, e1.entity_id)
        records = self.composition["audit"].tail(action_prefix="entity.abstain")
        self.assertTrue(records)  # 歧义留审计

    def test_entity_graph_hop_recall(self):
        """同实体条目经 graph 路一跳可达（实体多跳检索面）。"""
        e1 = self._add("u://1", "我一定要记住：张三负责支付系统，工号 12345", "张三")
        self._resolve([e1.entry_id])
        e2 = self._add("u://2", "我一定要记住：张三主导记忆内核，工单号 67890", "张三")
        self._resolve([e2.entry_id])
        from metamemory.query.recall import query_recall

        ctx = Context(deps={"store": self.store, "authz": self.composition["authz"]},
                      config=self.composition["config"])
        out = {}
        query_recall({"query": "支付系统 张三"}, out, ctx, make_tenant(), MetricsImpl(), Evolution())
        contents = " ".join(c["content"] for c in out["candidates"])
        self.assertIn("记忆内核", contents)  # 经实体一跳召回同实体条目

    def test_entity_persistence_roundtrip(self):
        """实体与别名落库：重启重建后 match 语义保持。"""
        from metamemory.domain.persist import PersistentMemoryStore

        e1 = self._add("u://1", "张三的内容", "张三")
        self._resolve([e1.entry_id])
        reopened = PersistentMemoryStore(self.composition["db"])
        state, hits = reopened.resolve_entity("张三")
        self.assertEqual(state, "match")
        self.assertEqual(hits[0].canonical_name, "张三")
        self.assertEqual(reopened.entries[e1.entry_id].entity_id, e1.entity_id)


class TestOAuthPkce(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from api.app import create_app
        from fastapi.testclient import TestClient

        cls.composition = bootstrap.build_composition(
            config=MetaMemoryConfig(storage=StorageConfig(data_dir=tempfile.mkdtemp())),
            db_path=":memory:")
        cls.composition["inference"] = _FakeProvider()
        cls.client = TestClient(create_app(cls.composition))
        cls.admin_key = cls.composition["keys"].create("t1", "d1", "alice", role="admin")

    def _authorize(self, challenge: str) -> dict:
        return self.client.get("/v1/oauth/authorize", headers={"Authorization": f"Bearer {self.admin_key}"},
                               params={"response_type": "code", "client_id": "agent-client",
                                       "code_challenge": challenge,
                                       "code_challenge_method": "S256",
                                       "redirect_uri": "http://localhost:9/callback"}).json()

    def test_full_pkce_flow_mints_agent_key(self):
        """RFC 7636 全流程：admin 同意 → 码 → verifier 兑换 → agent 角色受限 key。"""
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        code = self._authorize(challenge)["code"]
        resp = self.client.post("/v1/oauth/token", json={
            "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
            "client_id": "agent-client", "redirect_uri": "http://localhost:9/callback"})
        self.assertEqual(resp.status_code, 200, resp.text)
        token = resp.json()["access_token"]
        record = self.composition["keys"].authenticate(token)
        self.assertEqual(record["role"], "agent")          # Agent 受限角色
        self.assertEqual(record["visibility_ceiling"], "L2")
        # agent key 可读不可治理（AUTH-4030 角色闸）
        self.assertEqual(self.client.post("/v1/manage/forget", headers={"Authorization": f"Bearer {token}"},
                                          json={"memory_id": "mem_x", "mode": "gray"}).status_code, 403)

    def test_pkce_wrong_verifier_rejected(self):
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        code = self._authorize(challenge)["code"]
        resp = self.client.post("/v1/oauth/token", json={
            "grant_type": "authorization_code", "code": code,
            "code_verifier": secrets.token_urlsafe(48), "client_id": "agent-client"})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["detail"]["error"], "INVALID_GRANT")

    def test_code_single_use(self):
        """授权码单次语义：重放 → INVALID_GRANT（防重放攻击）。"""
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        code = self._authorize(challenge)["code"]
        payload = {"grant_type": "authorization_code", "code": code,
                   "code_verifier": verifier, "client_id": "agent-client"}
        self.assertEqual(self.client.post("/v1/oauth/token", json=payload).status_code, 200)
        self.assertEqual(self.client.post("/v1/oauth/token", json=payload).status_code, 400)

    def test_non_admin_cannot_consent(self):
        reader_key = self.composition["keys"].create("t1", "d1", "bob", role="reader")
        resp = self.client.get("/v1/oauth/authorize", headers={"Authorization": f"Bearer {reader_key}"},
                               params={"response_type": "code", "client_id": "c",
                                       "code_challenge": "a" * 43, "redirect_uri": "http://x"})
        self.assertEqual(resp.status_code, 403)


class TestOtelExporter(unittest.TestCase):
    def setUp(self):
        from metamemory_framework.observe.otel import SPAN_BUFFER

        SPAN_BUFFER.clear()  # 套件 AOP 污染隔离

    def test_flush_posts_otlp_json(self):
        """OTLP/HTTP JSON 导出：span 组装规范载荷 POST；未配置 endpoint=显式关闭。"""
        from metamemory_framework.observe.otel import OtlpSpanExporter, SPAN_BUFFER, record_span

        received: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            record_span("ingest.extract_deep", 100.0, 100.05, True, trace_id="abc123")
            exporter = OtlpSpanExporter(f"http://127.0.0.1:{httpd.server_address[1]}")
            self.assertEqual(exporter.flush(), 1)
            payload = received[0]
            span = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
            self.assertEqual(span["name"], "ingest.extract_deep")
            self.assertEqual(span["status"]["code"], "STATUS_CODE_OK")
            self.assertEqual(len(span["traceId"]), 32)
            self.assertEqual(len(span["spanId"]), 16)
        finally:
            httpd.shutdown()
        # 关闭态：无 endpoint → flush 零导出（显式配置选择）
        self.assertEqual(OtlpSpanExporter("").flush(), 0)
        SPAN_BUFFER.clear()

    def test_endpoint_down_retains_buffer(self):
        """端点故障：缓冲保留（至少一次），错误显式记录。"""
        from metamemory_framework.observe.otel import OtlpSpanExporter, SPAN_BUFFER, record_span

        record_span("ingest.normalize_event", 1.0, 1.01, True)
        exporter = OtlpSpanExporter("http://127.0.0.1:1")  # 拒连端点
        self.assertEqual(exporter.flush(), 0)
        self.assertIsNotNone(exporter.last_error)
        self.assertEqual(len(SPAN_BUFFER), 1)  # 保留待重试
        SPAN_BUFFER.clear()


class TestScheduler(unittest.TestCase):
    def test_due_job_fires_pipeline_with_audit(self):
        """schedules lite：kv 断点判到期 → 提交流程 + audit.schedule.fire；未到期不重复。"""
        from metamemory_framework.queue.worker import TaskWorker

        composition = bootstrap.build_composition(
            config=MetaMemoryConfig(
                storage=StorageConfig(data_dir=tempfile.mkdtemp()),
                scheduler=SchedulerConfig(enabled=True, jobs=[
                    {"name": "nightly-consolidate", "pipeline": "consolidate",
                     "interval_minutes": 60}])),
            db_path=":memory:")
        worker = TaskWorker(composition["engine"], composition["journal"],
                            flows=composition["flows"], audit=composition["audit"],
                            schedules=composition["config"]["scheduler"]["jobs"])
        # 断点为 0 → 立即到期
        worker._run_due_schedules(now=__import__("time").time() + 100000)
        fired = composition["audit"].tail(action_prefix="schedule.fire")
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["object_ref"], "nightly-consolidate")
        task_id = json.loads(fired[0]["detail"])["task_id"]
        record = composition["journal"].load_task(task_id)
        self.assertEqual(record["pipeline"], "consolidate")
        # 断点已记：立即再判 → 不重复触发
        worker._run_due_schedules(now=__import__("time").time() + 100000)
        self.assertEqual(len(composition["audit"].tail(action_prefix="schedule.fire")), 1)


if __name__ == "__main__":
    unittest.main()
