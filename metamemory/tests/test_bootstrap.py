"""组合根实际装配、空库和生命周期。"""

from common import IntegrationCase

import bootstrap


class TestComposition(IntegrationCase):
    def test_empty_store_and_valid_flows(self):
        self.assertEqual(self.store.entries, {})
        self.assertEqual(self.store.episodes, {})
        self.assertEqual(
            set(bootstrap.validate_flows(self.composition)), {"ingest", "nlp", "consolidate", "recompute", "publish"}
        )
        self.assertTrue(all(r["ok"] for r in bootstrap.validate_flows(self.composition).values()))

    def test_no_unrequested_source_writes(self):
        from pathlib import Path

        self.assertEqual(self.composition["object_store"].root, Path(self._tmp.name) / "objects")
        self.assertEqual(self.composition["db"].db_path.parent, Path(self._tmp.name))

    def test_only_installed_profile_can_start(self):
        from metamemory.config import MetaMemoryConfig

        with self.assertRaises(ValueError):
            bootstrap.build_composition(config=MetaMemoryConfig(), profile="full", db_path=":memory:")

    def test_bound_flow_version_missing_is_rejected(self):
        provider = bootstrap._flow_provider()
        self.assertIsNone(provider("ingest", 999999))
        self.assertIsNotNone(provider("ingest", self.composition["flows"]["ingest"].version))
