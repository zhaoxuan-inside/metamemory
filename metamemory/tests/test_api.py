"""通过真实 TCP HTTP 调用生产 FastAPI 应用。"""

from common import HttpIntegrationCase


class TestApi(HttpIntegrationCase):
    def test_add_accepts_and_persists_original(self):
        event = self.document_event()
        status, out = self.request("/v1/memories", event)
        self.assertEqual(status, 202)
        record = self.composition["journal"].load_task(out["task_id"])
        self.assertEqual(record["status"], "pending")
        status, public_task = self.request("/v1/tasks/" + out["task_id"])
        self.assertEqual(status, 200, public_task)
        self.assertEqual(set(public_task), {"task_id", "status", "pipeline", "steps"})
        self.assertNotIn("params", public_task)
        self.assertIsInstance(public_task["pipeline"], str)
        self.assertNotIn(event["content"], str(public_task))
        self.assertEqual(next(iter(self.store.episodes.values())).content, event["content"])

    def test_invalid_input_is_rejected(self):
        status, _ = self.request("/v1/memories", {"content": ""})
        self.assertEqual(status, 400)
        self.assertEqual(self.store.episodes, {})

    def test_actual_authentication_and_reader_scope(self):
        key = self.composition["keys"].create("t1", "d1", "reader", role="reader")
        status, _ = self.request("/v1/search", {"query": "MetaMemory"}, headers={})
        self.assertEqual(status, 401)
        status, _ = self.request("/v1/memories", self.document_event(), {"Authorization": "Bearer " + key})
        self.assertEqual(status, 403)

    def test_search_and_metrics_use_same_runtime(self):
        self.seed_entry()
        status, result = self.request("/v1/search", {"query": "MetaMemory"})
        # HTTP key is bound to the same t1/d1 identity as the true stored entry.
        self.assertEqual(status, 200)
        self.assertEqual(len(result["items"]), 1)
        import hashlib

        self.composition["keys"].grant_operator(hashlib.sha256(self.api_key.encode()).hexdigest())
        status, text = self.request("/v1/metrics")
        self.assertEqual(status, 200)
        self.assertIn("search_served", text)

    def test_mcp_lists_actual_tools(self):
        status, out = self.request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        self.assertEqual(status, 200)
        self.assertTrue(out["result"]["tools"])

    def test_single_entry_and_history_use_owner_identity(self):
        entry = self.seed_entry()
        key = self.composition["keys"].create("t1", "d1", "alice")
        headers = {"Authorization": "Bearer " + key}
        status, out = self.request("/v1/memories/" + entry.entry_id, headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(out["content"], entry.object_value)
        status, out = self.request("/v1/memories/" + entry.entry_id + "/history", headers=headers)
        self.assertEqual(status, 200)
        self.assertTrue(out["chain"])
        other = self.composition["keys"].create("t1", "d1", "bob", role="admin")
        for suffix in ("", "/history"):
            self.assertEqual(
                self.request("/v1/memories/" + entry.entry_id + suffix, headers={"Authorization": "Bearer " + other})[
                    0
                ],
                404,
            )
