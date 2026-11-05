"""P1 需求缺口验收：scope 三重面 / grep 原文捞回 / 意图三分 / importBatch / 备份 / 治理门。"""
import json
import tempfile
import unittest
from pathlib import Path

import bootstrap  # noqa: F401  sys.path 引导 + 步骤注册
from common import fake_nli_verdict, make_tenant  # noqa: F401
from metamemory.config import MetaMemoryConfig, StorageConfig
from metamemory_framework.container.types import Context, Evolution
from metamemory_framework.observe.metrics import MetricsImpl
from metamemory_framework.security.context import set_tenant


class _FakeProvider:
    """测试替身：extract/nli 全能力（评测工件，非系统路径）。"""

    def complete(self, request: dict) -> dict:
        if request.get("task") == "nli":  # NLI 裁判替身（语义见 common.fake_nli_verdict）
            verdict = fake_nli_verdict(request.get("prompt", ""))
            return {"text": '{"verdict": "%s", "confidence": 0.9}' % verdict,
                    "tokens": 5, "provider": "fake"}
        body = request.get("prompt", "").split("段落：\n", 1)[-1]
        return {"atoms": [{"text": line, "subject": "user", "predicate": "mentioned",
                           "quote": line, "entry_type": "fact"}
                          for line in body.split("\n") if line.strip()], "tokens": 20}


class P1TestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from api.app import create_app
        from fastapi.testclient import TestClient

        cls.composition = bootstrap.build_composition(
            config=MetaMemoryConfig(storage=StorageConfig(data_dir=tempfile.mkdtemp())),
            db_path=":memory:")
        cls.composition["inference"] = _FakeProvider()
        cls.client = TestClient(create_app(cls.composition))
        cls.primary_key = cls.composition["keys"].create("t1", "d1", "alice", note="primary")

    def _headers(self, key=None):
        return {"Authorization": f"Bearer {key or self.primary_key}"}

    def _tenant(self):
        from api.app import _tenant_from_headers
        from metamemory_framework.security.context import make_tenant

        headers = {"authorization": f"Bearer {self.primary_key}"}  # _identity 读小写键
        return make_tenant(*_tenant_from_headers(self.composition, headers))

    def _seed(self, content: str, uri: str):
        resp = self.client.post("/v1/memories", headers=self._headers(), json={
            "source_uri": uri, "content": content, "actor": "alice",
            "occurred_at": "2026-09-27T10:00:00+08:00"})
        self.assertEqual(resp.status_code, 202, resp.text)
        out: dict = {}
        self.composition["engine"].run_flow({"task_id": resp.json()["task_id"]}, out,
                                            _ctx(self.composition, self.primary_key),
                                            self._tenant(), _m(), _e())
        self.assertEqual(out.get("task_status"), "succeeded", out)


def _ctx(composition, key=None):
    from api.app import build_context

    tenant = _tenant_of(composition, key)
    return build_context(composition, tenant)


def _tenant_of(composition, key=None):
    from api.app import _tenant_from_headers
    from metamemory_framework.security.context import make_tenant

    headers = {"authorization": f"Bearer {key}"} if key else {}
    return make_tenant(*_tenant_from_headers(composition, headers))


def _m():
    return MetricsImpl()


def _e():
    return Evolution()


class TestSearchScopesAndIntent(P1TestBase):
    def test_scope_planes(self):
        """ADR 15 三重面：self 仅自己（默认）/ public 仅已发布 / network 含授权与发布。"""
        self._seed("我一定要记住：我在深圳做前端工程师，工号 54321", "conv://scope1")
        # self（默认）：本租户条目可达
        body = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "深圳 前端"}).json()
        self.assertTrue(body["items"], body)
        # public：未发布条目不可达
        body = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "深圳 前端", "scope": "public"}).json()
        self.assertEqual(body["items"], [])
        self.assertTrue(all(d["reason"] == "NOT_PUBLIC" for d in body["denials"]))
        # L5 主动公开（带允许目的集）→ public 面 + 目的闸匹配放行（约束 16）
        memory_id = [e.entry_id for e in self.composition["store"].entries.values()
                     if e.valid_to is None][-1]  # 最新活跃版本（非 supersedes 链旧版）
        token_resp = self.client.post("/v1/manage/visibility", headers=self._headers(),
                                      json={"memory_id": memory_id, "target_level": "L5",
                                            "allowed_purposes": ["job_matching"]})
        confirm = token_resp.json()["confirm_token"]
        self.client.post("/v1/manage/visibility", headers=self._headers(),
                         json={"memory_id": memory_id, "target_level": "L5",
                               "allowed_purposes": ["job_matching"], "confirm_token": confirm})
        body = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "深圳 前端", "scope": "public",
                                      "purpose": "job_matching"}).json()
        self.assertTrue(body["items"])
        # 目的不匹配 → 不入结果集（裁决谓词非记录项）
        body = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "深圳 前端", "scope": "public",
                                      "purpose": "ad_marketing"}).json()
        self.assertEqual(body["items"], [])

    def test_intent_timepoint_includes_closed_versions(self):
        """R5 意图三分：timepoint（时点查询）纳入 supersedes 关闭的历史版本。"""
        self._seed("我一定要记住：我在北京做后端工程师，工单号 12345", "conv://intent1")
        store = self.composition["store"]
        memory_id = next(iter(store.entries))
        # 纠错：旧版本被 supersedes 关闭
        self.client.post("/v1/manage/correct", headers=self._headers(),
                         json={"memory_id": memory_id, "correction": "我搬到了上海做后端，工单号 67890"})
        # fact（默认）：当前版本
        body = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "后端 工单", "intent": "fact"}).json()
        contents = " ".join(item["content"] for item in body["items"])
        self.assertIn("上海", contents)
        # timepoint：历史版本（北京）可查（双时态"当时为真"）
        body = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "北京 后端", "intent": "timepoint", "top_k": 20}).json()
        contents = " ".join(item["content"] for item in body["items"])
        self.assertIn("北京", contents)


class TestGrepRawLayer(P1TestBase):
    def test_grep_returns_raw_segments(self):
        """mode=grep：原文层捞回通道（fold/keep_raw 内容可达；owner-only；NDJSON 行）。"""
        self._seed("我一定要记住：我在北京做后端工程师，工号 12345", "conv://grep1")
        resp = self.client.post("/v1/search", headers=self._headers(),
                                json={"query": "后端工程师", "mode": "grep"})
        self.assertEqual(resp.headers["content-type"].split(";")[0], "application/x-ndjson")
        rows = [json.loads(line) for line in resp.text.splitlines()]
        self.assertTrue(rows)
        row = rows[0]
        for key in ("episode_id", "segment_id", "span", "text", "source_uri"):
            self.assertIn(key, row)
        self.assertIn("后端工程师", row["text"])
        # 跨租户不可见（原文 owner-only）
        other_key = self.composition["keys"].create("t_other", "d_other", "mallory")
        resp = self.client.post("/v1/search", headers=self._headers(other_key),
                                json={"query": "后端工程师", "mode": "grep"})
        self.assertEqual([json.loads(line) for line in resp.text.splitlines()], [])


class TestImportBatch(P1TestBase):
    def test_import_batch_contract(self):
        """API-002：分批轻导入——逐事件受理（独立幂等键），逐条报成功/失败。"""
        events = [{"source_uri": f"import://{i}", "content": f"我一定要记住：导入条目{i}，工单号 {1000+i}",
                   "actor": "alice", "occurred_at": "2026-09-27T10:00:00+08:00"} for i in range(5)]
        events.append({"source_uri": "import://bad", "content": "", "actor": "alice",
                       "occurred_at": "2026-09-27T10:00:00+08:00"})  # 空内容：归一层拒收
        resp = self.client.post("/v1/memories:importBatch", headers=self._headers(),
                                json={"events": events})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["accepted_count"], 5)
        self.assertEqual(len(body["errors"]), 1)
        self.assertEqual(body["errors"][0]["error"], "VALID-4001")
        # 重复导入 → 幂等重放
        resp = self.client.post("/v1/memories:importBatch", headers=self._headers(),
                                json={"events": events[:1]})
        self.assertTrue(resp.json()["accepted"][0]["replayed"])


class TestConflictQueue(P1TestBase):
    def test_true_contradiction_pends_with_gov_4230(self):
        """EARS：真矛盾（同实体同谓词非时间演进）→ 挂起 + conflict_queue + L4 被 GOV-4230 拦。"""
        self._seed("我一定要记住：我在北京做后端工程师，工单号 12345", "conv://cf1")
        # 语义矛盾（FakeProvider 判 contradict）→ 挂起不 supersedes
        self._seed("我不再在北京做后端工程师了，改去上海，工号 67890", "conv://cf2")
        store = self.composition["store"]
        pending = [e for e in store.entries.values() if e.conflict_pending]
        self.assertTrue(pending)
        conflicts = store.db.query("SELECT * FROM conflict_queue WHERE status='pending'")
        self.assertTrue(conflicts)
        # L4 发布被治理锁定（GOV-4230）
        out, meta = _call(self.composition, "manage_visibility", {
            "memory_id": pending[0].entry_id, "target_level": "L4",
            "confirm_token": self.composition["confirm_signer"].sign(pending[0].entry_id, "L4")},
            key=self.primary_key)
        self.assertFalse(meta["ok"])
        self.assertEqual(meta["reason_code"], "GOV_4230")


class TestBackup(unittest.TestCase):
    def test_backup_creates_snapshot(self):
        """安全基线·备份演练：SQLite backup API 在线一致快照（密文备份，不含 KEK）。"""
        from metamemory.domain.models import MemoryEpisode

        tmp = Path(tempfile.mkdtemp())
        from metamemory.config import MetaMemoryConfig, StorageConfig

        composition = bootstrap.build_composition(
            config=MetaMemoryConfig(storage=StorageConfig(data_dir=tmp)), db_path=str(tmp / "m.db"))
        composition["store"].add_episode(MemoryEpisode(
            episode_id="ep_bk", tenant_id="t1", domain_id="d1", source_uri="u://bk",
            content="备份前原文", actor="a", occurred_at="t"))
        target = bootstrap.backup_database(composition)
        self.assertTrue(target.exists())
        # 备份可独立打开且密文可解（同 KEK）
        import sys

        sys.path.insert(0, "src")
        from metamemory.domain.persist import PersistentMemoryStore

        restored = PersistentMemoryStore(target, keystore=composition["store"].keystore)
        self.assertEqual(restored.episodes["ep_bk"].content, "备份前原文")
        # 不同 KEK 无法解密（备份含密文不含 KEK——密钥与数据分离）
        with self.assertRaises(Exception):
            PersistentMemoryStore(target)


def _call(composition, verb, payload, key=None):
    from api.app import call_protocol

    headers = {"authorization": f"Bearer {key}"} if key else {}
    return call_protocol(composition, verb, payload, headers)  # (output, meta)


if __name__ == "__main__":
    unittest.main()
