"""chg-012 R1 实体合并治理：merge（重定向+账本）/merge_undo（重建+回迁+undone）。

错的合并必须可撤销且可追溯（ADR-003 纪律在实体层的兑现）。
"""

import unittest

from common import HttpIntegrationCase


class EntityGovernance(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.headers = {"Authorization": "Bearer " + self.api_key}
        store = self.composition["store"]
        db = store.db
        self.ent_a, self.ent_b = "ent_a" + "0" * 28, "ent_b" + "0" * 28
        for eid, name in ((self.ent_a, "星辰研究所"), (self.ent_b, "星辰研完所")):
            db.execute(
                "INSERT INTO entities(id,tenant_id,canonical_name,entity_type,mention_count,created_at) "
                "VALUES(?,?,?,'',2,?)",
                (eid, "t1", name, "2026-11-19"),
            )
        for i, target in enumerate((self.ent_a, self.ent_b)):
            db.execute("INSERT INTO entity_aliases(entity_id,alias) VALUES(?,?)", (target, f"alias{i}"))
        # 真实写路径播种（raw INSERT 与 schema 演进易漂移）
        from metamemory.memory.domain.models import MemoryEntry

        entry = MemoryEntry(
            entry_id="mem_lnk01", tenant_id="t1", domain_id="d1", subject="星辰研完所",
            predicate="observed_text", object_value="提到星辰研完所的会议。", entry_type="event",
            valid_from="2026-11-19T00:00:00+08:00", anchor_episode="ep_lnk", anchor_span=(0, 5),
            source_level="S1", confidence=1.0, visibility="L1", memory_layer="factual",
            entity_id=self.ent_b,
        )
        store.add_entry(entry)
        db.execute(
            "INSERT INTO memory_access(entry_id,owner_actor,memory_layer) VALUES('mem_lnk01','alice','factual') "
            "ON CONFLICT(entry_id) DO NOTHING"
        )

    def test_merge_redirects_and_undo_restores(self):
        db = self.composition["store"].db
        status, data = self.request(
            "/v1/protocol",
            {"action": "entity_merge", "body": {"entity_id": self.ent_a, "other_entity_id": self.ent_b,
                                                "basis": "typo_distinct"}},
            headers=self.headers,
        )
        self.assertEqual(status, 200, data)
        link_id = data["link_id"]
        redirected = db.query("SELECT entity_id, stale FROM memory_entries WHERE entry_id='mem_lnk01'")
        self.assertEqual(redirected[0]["entity_id"], self.ent_a)
        self.assertEqual(redirected[0]["stale"], 1, "重定向条目标 stale（血缘重算入口）")
        self.assertFalse(db.query("SELECT 1 FROM entities WHERE id=?", (self.ent_b,)))
        # 跨租户不可见实体的合并 → 拒绝
        status, data = self.request(
            "/v1/protocol",
            {"action": "entity_merge", "body": {"entity_id": self.ent_a, "other_entity_id": "ent_foreign"}},
            headers=self.headers,
        )
        self.assertEqual(status, 400)
        # 撤销：实体重建 + 条目回迁 + link undone
        status, data = self.request(
            "/v1/protocol", {"action": "entity_merge_undo", "body": {"link_id": link_id}}, headers=self.headers
        )
        self.assertEqual(status, 200, data)
        self.assertTrue(db.query("SELECT id FROM entities WHERE id=?", (self.ent_b,)))
        self.assertEqual(
            db.query("SELECT entity_id FROM memory_entries WHERE entry_id='mem_lnk01'")[0]["entity_id"], self.ent_b
        )
        self.assertEqual(db.query("SELECT status FROM entity_links WHERE link_id=?", (link_id,))[0]["status"], "undone")

    def test_same_entity_merge_rejected(self):
        status, data = self.request(
            "/v1/protocol",
            {"action": "entity_merge", "body": {"entity_id": self.ent_a, "other_entity_id": self.ent_a}},
            headers=self.headers,
        )
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
