"""正确性边界：图清理必须保留实体边，模式归纳不得生成固定文案。"""

from common import IntegrationCase

from metamemory.memory.ingest.consolidate import graph_cleanup, pattern_induce
from metamemory.memory.ingest.entity import resolve_entities


class TestDataBoundaries(IntegrationCase):
    def test_entity_edges_survive_cleanup(self):
        entry = self.seed_entry()
        self.assertTrue(self.call(resolve_entities, {"entry_ids": [entry.entry_id]})[0])
        edges = {e.edge_id for e in self.store.edges}
        self.call(graph_cleanup, {})
        self.assertEqual({e.edge_id for e in self.store.edges}, edges)

    def test_pattern_requires_independent_contexts(self):
        entry = self.seed_entry()
        for _ in range(3):
            from dataclasses import replace

            self.store.add_entry(replace(entry, entry_id=self.store.next_id("mem")))
        ok, out = self.call(pattern_induce, {})
        self.assertTrue(ok)
        self.assertEqual(out["induced"], 0)
        self.assertFalse(any(e.entry_type == "pattern" for e in self.store.entries.values()))


class TestMetricEvidence(IntegrationCase):
    def test_empty_fold_inventory_has_no_fabricated_score(self):
        from metamemory.memory.ingest.consolidate import compress_fold

        ok, result = self.call(compress_fold, {})
        self.assertTrue(ok)
        self.assertIsNone(result["storage_completeness"])
        self.assertEqual(result["fold_routed"], 0)
