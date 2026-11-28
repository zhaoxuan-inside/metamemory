"""chg-012 R3 主题卷：词面聚类建卷/幂等更新/漂移懒惰级联/重算。

纯算法机制直测（词面聚类零模型）；成员条目经真实 store 写入。
"""

import json
import unittest

from common import IntegrationCase


class ThemeConsolidation(IntegrationCase):
    def _seed_entry(self, entry_id, text, terms):
        from metamemory.memory.domain.models import MemoryEntry

        entry = MemoryEntry(
            entry_id=entry_id, tenant_id=self.tenant.tenant_id, domain_id=self.tenant.domain_id,
            subject="alice", predicate="observed_text", object_value=text,
            entry_type="event", valid_from="2026-11-19T00:00:00+08:00",
            anchor_episode="ep_theme", anchor_span=(0, 8), source_level="S1", confidence=1.0,
            visibility="L1", memory_layer="factual",
        )
        self.store.add_entry(entry)
        self.store.db.execute(
            "INSERT INTO memory_access(entry_id,owner_actor,memory_layer) VALUES(?,?,?) "
            "ON CONFLICT(entry_id) DO NOTHING",
            (entry_id, self.tenant.actor, "factual"),
        )
        for term, weight in terms:
            self.store.db.execute(
                "INSERT INTO memory_terms(entry_id,tenant_id,term,weight) VALUES(?,?,?,?) "
                "ON CONFLICT(entry_id,term) DO UPDATE SET weight=excluded.weight",
                (entry_id, self.tenant.tenant_id, term, weight),
            )
        return entry

    def _consolidate(self):
        from metamemory_framework.container.types import Evolution

        out = {}
        ok = self.composition["registry"].lookup("theme.consolidate")(
            {}, out, self.context, self.tenant, self.metrics, Evolution()
        )
        return ok, out

    def test_consolidate_builds_volume_from_term_clusters(self):
        for i, (text, terms) in enumerate([
            ("星辰研究所的产品评审流程很严格。", [("星辰研究所", 2.0), ("产品评审", 1.5), ("流程", 1.0)]),
            ("参加了星辰研究所的产品评审会议。", [("星辰研究所", 2.0), ("产品评审", 1.4), ("会议", 1.0)]),
            ("星辰研究所产品评审的反馈很直接。", [("星辰研究所", 2.0), ("产品评审", 1.3), ("反馈", 1.0)]),
            ("周末去爬山了，天气很好。", [("爬山", 1.5), ("周末", 1.2), ("天气", 1.0)]),
        ]):
            self._seed_entry(f"mem_theme_{i:02d}", text, terms)
        ok, out = self._consolidate()
        self.assertTrue(ok)
        self.assertGreaterEqual(out["built"], 1, f"应聚出主题卷: {out}")
        rows = self.composition["db"].query("SELECT * FROM theme_volumes")
        volume = rows[0]
        member_ids = json.loads(volume["member_entry_ids"])
        self.assertEqual(len(member_ids), 3, "共享≥2 词的三条聚成一卷；独立条目不入卷")
        self.assertIn("星辰研究所", volume["title"])
        self.assertIn("mem_theme_00", volume["digest_text"])  # 锚点引用纪律
        # 幂等：再次巩固不重复建卷
        ok, out = self._consolidate()
        self.assertEqual(out["built"], 0)
        self.assertEqual(out["updated"], 0)
        # 列表面含漂移分
        from metamemory_framework.container.types import Evolution

        out_list = {}
        self.composition["registry"].lookup("theme.list")(
            {}, out_list, self.context, self.tenant, self.metrics, Evolution()
        )
        self.assertEqual(out_list["volumes"][0]["drift_score"], 0)

    def test_member_invalidation_cascades_to_stale_and_rebuild(self):
        self._seed_entry(
            "mem_theme_10", "项目复盘会的结论是延期两周。", [("复盘会", 2.0), ("延期", 1.5), ("项目", 1.0)]
        )
        self._seed_entry("mem_theme_11", "复盘会确认了延期的原因。", [("复盘会", 2.0), ("延期", 1.4), ("项目", 0.9)])
        self._seed_entry("mem_theme_12", "复盘会的纪要已经归档。", [("复盘会", 1.8), ("项目", 1.1), ("纪要", 1.0)])
        ok, out = self._consolidate()
        self.assertGreaterEqual(out["built"], 1)
        theme_row = self.composition["db"].query("SELECT theme_id, member_entry_ids FROM theme_volumes")[0]
        theme_id = theme_row["theme_id"]
        # 两个成员失效（硬遗忘路径的派生面：stale+valid_to）→ 漂移超阈
        for eid in json.loads(theme_row["member_entry_ids"])[:2]:
            self.store.db.execute(
                "UPDATE memory_entries SET stale=1, valid_to='2026-11-20T00:00:00+08:00' WHERE entry_id=?", (eid,)
            )
        from metamemory_framework.container.types import Evolution

        out_list = {}
        self.composition["registry"].lookup("theme.list")(
            {}, out_list, self.context, self.tenant, self.metrics, Evolution()
        )
        volume = next(v for v in out_list["volumes"] if v["theme_id"] == theme_id)
        self.assertEqual(volume["stale"], 1, "漂移>0.5 应标 stale")
        self.assertGreater(volume["drift_score"], 0.5)
        # 重算：失效成员退出聚类 → 卷瘦身或重组
        rebuild_out = {}
        self.composition["registry"].lookup("theme.rebuild")(
            {}, rebuild_out, self.context, self.tenant, self.metrics, Evolution()
        )
        rebuilt = self.composition["db"].query(
            "SELECT member_entry_ids, stale FROM theme_volumes WHERE theme_id=?", (theme_id,)
        )
        self.assertTrue(rebuilt)


if __name__ == "__main__":
    unittest.main()
