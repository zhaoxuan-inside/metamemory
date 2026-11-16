"""正式无模型 NLP：实际项目文档写入、关联、原文对齐和检索。"""

from common import REPO_ROOT, IntegrationCase

from metamemory.config import processing_mode


class TestNlp(IntegrationCase):
    def test_auto_mode_produces_anchored_memory_without_gateway(self):
        event = self.document_event()
        ok, accepted = self.call(self.composition["protocol"]["add"], {"event": event})
        self.assertTrue(ok)
        self.assertEqual(accepted["processing_mode"], "nlp")
        ok, done = self.call(self.composition["engine"].run_flow, {"task_id": accepted["task_id"]})
        self.assertTrue(ok, done)
        self.assertGreater(len(self.store.entries), 0)
        for entry in self.store.entries.values():
            self.assertEqual(event["content"][entry.anchor_span[0] : entry.anchor_span[1]], entry.object_value)
        ok, out = self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})
        self.assertTrue(ok)
        self.assertTrue(out["items"])
        self.assertEqual(out["items"][0]["processing"]["verification"], "verbatim_only")
        self.assertEqual(out["items"][0]["confidence_label"], "verbatim")
        self.assertTrue(self.store.entities)
        self.assertTrue(any(e.evidence.get("rule") == "shared_keywords" for e in self.store.edges))
        self.assertEqual(self.composition["db"].query("SELECT COUNT(*) AS n FROM llm_calls")[0]["n"], 0)

    def test_two_actual_documents_link_by_keywords_without_crossing_domain(self):
        texts = [(REPO_ROOT / "README.md").read_text(), (REPO_ROOT / "_01_business/01_requirements.md").read_text()]
        episodes = []
        for text in texts:
            event = self.document_event()
            event["content"] = text
            _, accepted = self.call(self.composition["protocol"]["add"], {"event": event})
            self.assertTrue(self.call(self.composition["engine"].run_flow, {"task_id": accepted["task_id"]})[0])
            episodes.append(self.composition["journal"].load_task(accepted["task_id"])["params"]["episode_id"])
        cross_source = [
            e
            for e in self.store.edges
            if e.edge_type == "contextual"
            and self.store.entries[e.src_id].anchor_episode != self.store.entries[e.dst_id].anchor_episode
        ]
        self.assertTrue(cross_source)
        from metamemory_framework.security.context import make_tenant

        self.tenant = make_tenant("t1", "other-domain", "alice")
        self.assertEqual(self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})[1]["items"], [])

    def test_explicit_modes_and_invalid_configuration(self):
        from metamemory.config import MetaMemoryConfig

        self.assertEqual(
            processing_mode(
                {
                    "processing": {"mode": "nlp"},
                    "inference": {"base_url": "https://example.invalid", "model": "configured"},
                }
            ),
            "nlp",
        )
        self.assertEqual(processing_mode({"processing": {"mode": "model"}}), "model")
        with self.assertRaises(ValueError):
            MetaMemoryConfig.from_dict({"processing": {"mode": "unknown"}})
