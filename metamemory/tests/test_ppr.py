"""chg-012 R4 PPR 多跳召回：实体桥接的兄弟条目经 PPR 路出现（字面无命中的关联发现）。"""

import json
import unittest

from common import HttpIntegrationCase


class PprRecall(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.composition["worker"].start()
        self.addCleanup(self.composition["worker"].stop)
        # 两条同实体条目：entry1 命中查询词，entry2 仅经实体桥可达
        store = self.composition["store"]
        from metamemory.memory.domain.models import MemoryEntry

        self.entity_id = "ent_ppr01"
        for i, (eid, text) in enumerate([
            ("mem_ppr01", "星辰研究所发布了新产品线。"),
            ("mem_ppr02", "星辰研究所同时宣布了融资计划。"),
        ]):
            entry = MemoryEntry(
                entry_id=eid, tenant_id="t1", domain_id="d1", subject="星辰研究所",
                predicate="observed_text", object_value=text, entry_type="event",
                valid_from="2026-11-19T00:00:00+08:00", anchor_episode="ep_ppr", anchor_span=(0, 8),
                source_level="S1", confidence=1.0, visibility="L1", memory_layer="factual",
                entity_id=self.entity_id,
            )
            store.add_entry(entry)
            store.db.execute(
                "INSERT INTO memory_access(entry_id,owner_actor,memory_layer) VALUES(?,?,?) "
                "ON CONFLICT(entry_id) DO NOTHING",
                (eid, "alice", "factual"),
            )
            store.db.execute(
                "INSERT INTO association_edges(edge_id,tenant_id,edge_type,src_id,dst_id,"
                "valid_from,created_at,evidence) VALUES(?,?,?,?,?,?,?,?)",
                (
                    f"edge_ppr{i}", "t1", "entity", eid, self.entity_id,
                    "2026-11-19T00:00:00+08:00", "2026-11-19T00:00:00+08:00", json.dumps({"rule": "test_seed"})
                ),
            )
        self.composition["fts"].index("entries", "mem_ppr01", "星辰研究所发布了新产品线。")
        self.composition["fts"].index("entries", "mem_ppr02", "星辰研究所同时宣布了融资计划。")

    def test_sibling_entry_surfaces_via_ppr(self):
        """查询"新产品线"字面只命中 entry1；PPR 经实体桥把 entry2 带入候选。"""
        status, data = self.request("/v1/search", {"query": "新产品线", "scope": "self"})
        self.assertEqual(status, 200, data)
        items = data.get("items") or []
        ids = {i.get("memory_id") for i in items}
        self.assertIn("mem_ppr01", ids)
        self.assertIn("mem_ppr02", ids, "同实体兄弟条目应经 PPR 路出现")


if __name__ == "__main__":
    unittest.main()
