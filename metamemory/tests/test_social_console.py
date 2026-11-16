"""Consumer surface and proxy exercise the same authenticated HTTP API and real database."""

import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from common import HttpIntegrationCase
from metamemory_console.server import ConsoleApp, make_handler


class TestSocialConsole(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.console = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ConsoleApp(self.base)))
        thread = threading.Thread(target=self.console.serve_forever, daemon=True)
        thread.start()
        self.console_base = f"http://127.0.0.1:{self.console.server_port}"

        def shutdown():
            self.console.shutdown()
            self.console.server_close()
            thread.join(timeout=3)

        self.addCleanup(shutdown)
        self.composition["worker"].start()
        self.b = {"Authorization": "Bearer " + self.composition["keys"].create("t2", "d2", "bob", role="admin")}

    def proxy(self, path, body=None, headers=None):
        req = urllib.request.Request(
            self.console_base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Content-Type": "application/json",
                **({"Authorization": "Bearer " + self.api_key} if headers is None else headers),
            },
        )
        try:
            response = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            data = response.read()
            return response.status, json.loads(data) if "json" in response.headers.get(
                "Content-Type", ""
            ) else data.decode()

    def test_social_page_static_assets_and_authenticated_identity(self):
        status, html = self.proxy("/social", headers={})
        self.assertEqual(status, 200)
        self.assertIn("进入你的记忆空间", html)
        self.assertEqual(self.proxy("/social.js", headers={})[0], 200)
        self.assertEqual(self.proxy("/api/identity", headers={})[0], 401)
        status, who = self.proxy("/api/identity")
        self.assertEqual((status, who["actor"]), (200, "alice"))
        self.assertEqual(self.proxy("/api/social/intents", headers={})[0], 401)

    def ordinary_memory(self, content, memory_layer=None):
        body = {"content": content}
        if memory_layer is not None:
            body["memory_layer"] = memory_layer
        status, accepted = self.proxy("/api/add", body)
        self.assertEqual(status, 202, accepted)
        self.assertEqual(accepted["processing_mode"], "nlp")
        task_id = accepted["task_id"]
        deadline = time.monotonic() + 15
        state = {}
        while time.monotonic() < deadline:
            status, state = self.proxy("/api/tasks/" + task_id)
            self.assertEqual(status, 200, state)
            self.assertNotIn("params", state)
            self.assertNotIn("out", state)
            for step in state.get("steps", {}).values():
                self.assertNotIn("output", step)
            if state["status"] in ("succeeded", "failed", "partial", "canceled"):
                break
            time.sleep(0.05)
        self.assertEqual(state.get("status"), "succeeded", state)
        status, own = self.proxy("/api/protocol", {"action": "layer_list", "body": {}})
        self.assertEqual(status, 200, own)
        entries = [row for row in own["memories"] if content in row["content"]]
        self.assertTrue(entries, own)
        for entry in entries:
            actual = self.store.entries[entry["memory_id"]]
            self.assertNotEqual(actual.entry_type, "intent")
            self.assertEqual(actual.memory_layer, memory_layer or "sensitive")
            self.assertIsNone(self.store.get_intent(actual.entry_id))
        return entries[0]["memory_id"], task_id

    def test_ordinary_factual_save_preserves_layer_and_task_scope(self):
        mid, task_id = self.ordinary_memory("ordinaryconsole remembered a useful meeting", "factual")
        self.assertEqual(self.store.entries[mid].entry_type, "event")
        self.assertEqual(self.proxy("/api/tasks/" + task_id, headers=self.b)[0], 404)
        self.assertEqual(self.proxy("/api/tasks/" + task_id, headers={})[0], 401)
        self.assertEqual(self.proxy("/api/tasks/" + task_id + "/events")[0], 404)
        self.assertEqual(self.proxy("/api/tasks/../../keys")[0], 404)

    def test_real_consumer_flow_through_proxy(self):
        mid, _ = self.ordinary_memory("socialconsole collaboration project")
        self.assertEqual(self.proxy("/api/social/intents")[1]["items"], [])
        status, rel = self.proxy(
            "/api/relationships",
            {"target": {"tenant_id": "t2", "domain_id": "d2", "actor": "bob"}},
        )
        self.assertEqual(status, 200, rel)
        rid = rel["relationship_id"]
        self.assertEqual(
            self.proxy("/api/relationships", headers=self.b)[1]["items"][0]["state"],
            "pending",
        )
        self.assertEqual(
            self.proxy(f"/api/relationships/{rid}/respond", {"decision": "accept"}, self.b)[0],
            200,
        )
        # Old direct sharing is now explicitly refused, even after contact acceptance.
        self.assertEqual(
            self.proxy(
                f"/api/relationships/{rid}/shares",
                {"memory_id": mid, "purposes": ["search", "agent-context"]},
            )[0],
            400,
        )
        for path, body in (
            ("/api/search?q=socialconsole&scope=network&purpose=search", None),
            ("/api/context", {"query": "socialconsole", "scope": "network"}),
        ):
            self.assertEqual(self.proxy(path, body, self.b)[1]["items"], [])

        status, layers = self.proxy("/api/protocol", {"action": "layer_list", "body": {}})
        self.assertEqual(status, 200, layers)
        self.assertEqual(layers["memories"][0]["memory_layer"], "sensitive")
        status, profile = self.proxy(
            "/api/protocol",
            {
                "action": "layer_profile_create",
                "body": {
                    "content": "socialconsole permitted synthetic profile",
                    "source_ids": [mid],
                },
            },
        )
        self.assertEqual(status, 200, profile)
        query = "/api/search?q=socialconsole&scope=network&purpose=search"
        self.assertEqual(self.proxy(query, headers=self.b)[1]["items"], [])
        status, enabled = self.proxy(
            "/api/protocol",
            {
                "action": "layer_profile_set",
                "body": {
                    "memory_id": profile["memory_id"],
                    "enabled": True,
                    "audience": "contacts",
                    "expected_revision": profile["revision"],
                },
            },
        )
        self.assertEqual(status, 200, enabled)
        for path, body in (
            (query, None),
            ("/api/context", {"query": "socialconsole", "scope": "network"}),
        ):
            status, found = self.proxy(path, body, self.b)
            self.assertEqual(status, 200, found)
            self.assertEqual([row["memory_id"] for row in found["items"]], [profile["memory_id"]])
            self.assertNotIn("collaboration project", json.dumps(found))
        self.assertEqual(self.proxy("/api/social/intents")[1]["items"], [])
        # Legacy withdrawal remains usable for clearing old grants; no direct share is created.
        self.assertEqual(self.proxy(f"/api/relationships/{rid}/shares/{mid}/withdraw", {})[0], 200)
        status, disabled = self.proxy(
            "/api/protocol",
            {
                "action": "layer_profile_set",
                "body": {
                    "memory_id": profile["memory_id"],
                    "enabled": False,
                    "audience": "contacts",
                    "expected_revision": enabled["revision"],
                },
            },
        )
        self.assertEqual(status, 200, disabled)
        self.assertEqual(self.proxy(query, headers=self.b)[1]["items"], [])
        self.assertEqual(
            self.proxy("/api/context", {"query": "socialconsole", "scope": "network"}, self.b)[1]["items"],
            [],
        )

    def test_own_intent_list_filters_actor_domain_ceiling_and_pagination(self):
        for n in range(3):
            self.assertEqual(
                self.proxy(
                    "/api/intents",
                    {"content": f"own declaration {n}", "visibility": "L2"},
                )[0],
                200,
            )
        other = {"Authorization": "Bearer " + self.composition["keys"].create("t1", "d1", "mallory")}
        self.assertEqual(
            self.proxy(
                "/api/intents",
                {"content": "another actor declaration", "visibility": "L2"},
                other,
            )[0],
            200,
        )
        status, first = self.proxy("/api/social/intents?limit=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(first["items"]), 2)
        status, last = self.proxy("/api/social/intents?limit=2&after=" + first["next_cursor"])
        self.assertEqual(status, 200)
        self.assertEqual(len(last["items"]), 1)
        self.assertEqual(self.proxy("/api/social/intents", headers=self.b)[1]["items"], [])
        low = {
            "Authorization": "Bearer "
            + self.composition["keys"].create("t1", "d1", "alice", role="reader", visibility_ceiling="L1")
        }
        self.assertEqual(self.proxy("/api/social/intents", headers=low)[1]["items"], [])
        agent = {"Authorization": "Bearer " + self.composition["keys"].create("t1", "d1", "alice", role="agent")}
        self.assertEqual(len(self.proxy("/api/social/intents", headers=agent)[1]["items"]), 0)
        self.assertEqual(self.proxy("/api/social/intents?limit=0")[0], 400)

    def test_proxy_does_not_offer_arbitrary_backend_paths(self):
        self.assertEqual(self.proxy("/api/relationships/../../keys", {})[0], 404)
        self.assertEqual(self.proxy("/api/keys/arbitrary-admin-path", {})[0], 404)
        self.assertEqual(self.proxy("/api/keys", {"role": "agent", "note": "explicit proxy fixture"})[0], 200)
        self.assertEqual(self.proxy("/api/keys", headers={})[0], 401)
        status, keys = self.proxy("/api/keys")
        self.assertEqual(status, 200, keys)
        self.assertTrue(keys["keys"])
        self.assertEqual(self.proxy("/api/protocol", {"action": "layer_list", "body": {}}, headers={})[0], 401)
        self.assertEqual(self.proxy("/api/protocol", {"action": "not-a-protocol-action", "body": {}})[0], 400)
        self.assertEqual(
            self.proxy("/api/context", {"query": "socialconsole", "purpose": "search"})[0],
            400,
        )
