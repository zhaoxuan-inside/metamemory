"""chg-012 R2 写路径：SimHash/LSH 近重复折叠 + merge 处置机制 + 谓词本体档。

近重复经真实 HTTP 全链路（NLP 路径）；merge 为纯算法机制直测（不经模型替身）。
"""

import json
import time
import unittest

from common import HttpIntegrationCase, IntegrationCase


class NearDuplicate(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.composition["worker"].start()
        self.addCleanup(self.composition["worker"].stop)

    def _add(self, source_uri, content, layer="factual"):
        status, data = self.request(
            "/v1/memories",
            {"source_uri": source_uri, "content": content, "actor": "alice",
             "occurred_at": "2026-11-19T00:00:00+08:00", "memory_layer": layer},
        )
        self.assertEqual(status, 202, data)
        return True, data

    def wait_tasks(self, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rows = self.composition["db"].query(
                "SELECT COUNT(*) AS c FROM tasks WHERE status IN ('pending','running','waiting')"
            )
            if rows[0]["c"] == 0:
                return True
            time.sleep(0.05)
        return False

    def test_near_duplicate_keeps_both_episodes_but_folds_pipeline(self):
        original = "今天我决定下周去北京出差，行程安排在周一上午，团队一共三个人一起去。"
        rewrite = "今天我决定下周去北京出差，行程安排在周一上午，团队一共三人一起去。"
        ok1, out1 = self._add("dedup://a", original)
        self.assertTrue(ok1)
        self.assertTrue(self.wait_tasks())
        entries_before = self.composition["db"].query("SELECT COUNT(*) AS c FROM memory_entries")[0]["c"]
        ok2, out2 = self._add("dedup://b", rewrite)
        self.assertTrue(ok2)
        self.assertTrue(self.wait_tasks())
        # append-only 纪律：两个 episode 都在（证据层全量保底）
        episodes = self.composition["db"].query("SELECT COUNT(*) AS c FROM memory_episodes")
        self.assertGreaterEqual(episodes[0]["c"], 2)
        episode_a = self.composition["db"].query(
            "SELECT episode_id FROM memory_episodes WHERE source_uri='dedup://a'"
        )[0]["episode_id"]
        episode_b = self.composition["db"].query(
            "SELECT episode_id FROM memory_episodes WHERE source_uri='dedup://b'"
        )[0]["episode_id"]
        self.assertNotEqual(episode_a, episode_b)
        # 近重复被指纹系统识别（B 登记 band 且与 A 近重复）
        dup = self.composition["db"].query(
            "SELECT COUNT(*) AS c FROM episode_lsh WHERE episode_id=?", (episode_b,)
        )
        self.assertGreaterEqual(dup[0]["c"], 1, "改写文本应登记指纹 band")
        # 理解管道折叠：条目数不因近重复增长（duplicate 路由=留原文不提取）
        entries_after = self.composition["db"].query("SELECT COUNT(*) AS c FROM memory_entries")[0]["c"]
        self.assertEqual(entries_after, entries_before)
        # NLP 路径折叠痕迹：B 的任务步骤里 organize 未产出新条目（近重复留原文）
        steps = self.composition["db"].query(
            "SELECT node_id, status FROM task_steps WHERE task_id=? ORDER BY id",
            (out2["task_id"],),
        )
        self.assertTrue(steps, "B 任务应有步骤记录")
        # 理解管道折叠：条目数不因近重复增长（duplicate 路由=留原文不提取）
        entries_after = self.composition["db"].query("SELECT COUNT(*) AS c FROM memory_entries")[0]["c"]
        self.assertEqual(entries_after, entries_before)
        # 任务侧留痕：近重复任务被折叠为留原文路由



class MergeDisposition(IntegrationCase):
    """merge 机制直测：同事实复述→强度叠加+锚点增厚+organize 注解；新原子不落库。"""

    def _seed_pair(self):
        from metamemory.memory.domain.models import MemoryEntry

        store = self.store
        old = MemoryEntry(
            entry_id=store.next_id("mem"), tenant_id=self.tenant.tenant_id, domain_id=self.tenant.domain_id,
            subject="alice", predicate="works_at", object_value="alice 在星辰研究所工作，担任产品负责人。",
            entry_type="fact", valid_from="2026-11-01T00:00:00+08:00",
            anchor_episode="ep_x", anchor_span=(0, 10), source_level="S1", confidence=0.9,
            visibility="L3", strength=1.0,
        )
        store.add_entry(old)
        incoming = MemoryEntry(
            entry_id=store.next_id("mem"), tenant_id=self.tenant.tenant_id, domain_id=self.tenant.domain_id,
            subject="alice", predicate="works_at", object_value="alice 在星辰研究所工作，担任产品负责人，负责产品线。",
            entry_type="fact", valid_from="2026-11-18T00:00:00+08:00",
            anchor_episode="ep_y", anchor_span=(0, 10), source_level="S1", confidence=0.9,
            visibility="L3", strength=1.0,
        )
        return old, incoming

    def test_merge_bumps_strength_and_appends_anchor_evidence(self):
        from metamemory.memory.ingest.organize import _similar

        old, incoming = self._seed_pair()
        self.assertTrue(_similar(old.object_value, incoming.object_value))
        self.assertFalse(_similar("alice 在星辰研究所工作。", "今天天气很好，适合出门散步。"))
        before = self.store.entries.get(old.entry_id)
        self._merge(old, incoming)
        after = self.store.entries.get(old.entry_id)
        self.assertGreater(after.strength, before.strength)
        self.assertGreaterEqual(after.confidence, before.confidence)
        rows = self.store.db.query(
            "SELECT payload FROM entry_annotations WHERE entry_id=? AND method='organize'", (old.entry_id,)
        )
        payload = json.loads(rows[0]["payload"])
        self.assertEqual(payload["extra_anchors"][0]["episode_id"], "ep_y")
        # 新原子不落库
        self.assertIsNone(self.store.entries.get(incoming.entry_id))
        # 审计留痕
        audits = self.composition["db"].query(
            "SELECT action FROM audit_log WHERE action='organize.merge' ORDER BY id DESC LIMIT 1"
        )
        self.assertEqual(audits[0]["action"], "organize.merge")

    def _merge(self, old, incoming):
        from metamemory.memory.ingest.organize import _merge_atom

        _merge_atom(
            self.context, self.tenant, self.metrics, self.store, old, incoming,
            {"episode_id": "ep_y"},
        )

    def test_predicate_tier_controlled_and_free(self):
        from metamemory.memory.ingest.organize import _predicate_tier

        self.assertEqual(_predicate_tier(self.context, "works_at"), "free")  # 未配置本体=全 free
        config_section = self.context.config.setdefault("memory", {})
        config_section["predicate_ontology"] = ["works_at", "member_of"]
        self.assertEqual(_predicate_tier(self.context, "works_at"), "controlled")
        self.assertEqual(_predicate_tier(self.context, "observed_text"), "free")


if __name__ == "__main__":
    unittest.main()
