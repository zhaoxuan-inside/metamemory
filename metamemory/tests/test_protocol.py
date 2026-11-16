"""正式协议面对真实任务日志、预算和原文的约束。"""

from common import IntegrationCase


class TestProtocol(IntegrationCase):
    def test_add_is_idempotent_and_snapshots_identity(self):
        event = self.document_event()
        ok, first = self.call(self.composition["protocol"]["add"], {"event": event})
        self.assertTrue(ok)
        ok, second = self.call(self.composition["protocol"]["add"], {"event": event})
        self.assertTrue(ok)
        self.assertEqual(first["task_id"], second["task_id"])
        record = self.composition["journal"].load_task(first["task_id"])
        self.assertEqual(record["params"]["_identity"]["domain_id"], self.tenant.domain_id)
        self.assertNotIn("api_key", record["config_snapshot"]["inference"])

    def test_quota_uses_persisted_pending_tasks(self):
        self.context.config["quota"]["max_pending_events"] = 1
        self.assertTrue(self.call(self.composition["protocol"]["add"], {"event": self.document_event()})[0])
        ok, _ = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        self.assertFalse(ok)
        self.assertEqual(self.evolution.reason_code, "QUOTA_EXCEEDED")

    def test_search_honors_configured_token_budget(self):
        entry = self.seed_entry()
        self.context.config["recall"]["token_budget"] = 1
        ok, out = self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})
        self.assertTrue(ok)
        self.assertEqual(out["items"], [])
        self.context.config["recall"]["token_budget"] = 4096
        _, out = self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})
        self.assertIn(entry.entry_id, [i["memory_id"] for i in out["items"]])

    def test_stale_is_not_served_as_current(self):
        entry = self.seed_entry()
        entry.stale = True
        self.store.set_entry_stale(entry)
        _, out = self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})
        self.assertEqual(out["items"], [])
