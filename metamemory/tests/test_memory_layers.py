"""Synthetic identities exercise actual HTTP and real database layer enforcement.

These are integration fixtures, not user research, real profiles or model responses.
"""

import hashlib
import json
import time
from dataclasses import replace

from common import HttpIntegrationCase

from metamemory.memory.domain.models import PublishedItem


class MemoryLayerScenarios:
    def setUp(self):
        super().setUp()
        self.owner = {"Authorization": "Bearer " + self.api_key}
        self.agent_key = self.composition["keys"].create("t1", "d1", "alice-agent", role="agent", owner_actor="alice")
        self.agent = self.headers(self.agent_key)
        self.second_agent_key = self.composition["keys"].create(
            "t1", "d1", "alice-agent", role="agent", owner_actor="alice"
        )
        self.second_agent = self.headers(self.second_agent_key)
        self.foreign = self.headers(self.composition["keys"].create("t1", "d1", "bob", role="admin"))
        self.foreign_agent = self.headers(
            self.composition["keys"].create("t1", "d1", "bob-agent", role="agent", owner_actor="bob")
        )
        self.outsider = self.headers(self.composition["keys"].create("t2", "d2", "carol", role="admin"))

    @staticmethod
    def headers(key):
        return {"Authorization": "Bearer " + key}

    def action(self, action, body=None, headers=None):
        return self.request("/v1/protocol", {"action": action, "body": body or {}}, headers)

    def success(self, action, body=None, headers=None):
        status, out = self.action(action, body, headers)
        self.assertEqual(status, 200, out)
        return out

    def classify(self, entry, layer):
        return self.success(
            "layer_classify",
            {
                "memory_id": entry.entry_id,
                "memory_layer": layer,
                "confirm": True,
            },
        )

    def listing(self, headers=None):
        out = self.success("layer_list", headers=headers)
        self.assertIsInstance(out["memories"], list)
        return {m["memory_id"]: m for m in out["memories"]}

    def search(self, headers=None, purpose="search", scope="self"):
        status, out = self.request(
            "/v1/search",
            {
                "query": "MetaMemory",
                "purpose": purpose,
                "scope": scope,
            },
            headers,
        )
        self.assertEqual(status, 200, out)
        return {item["memory_id"] for item in out["items"]}

    def context_results(self, headers=None, scope="self"):
        status, out = self.request("/v1/context", {"query": "MetaMemory", "scope": scope}, headers)
        self.assertEqual(status, 200, out)
        return {item["memory_id"] for item in out["items"]}

    def profile(self, source):
        return self.success(
            "layer_profile_create",
            {
                "content": "MetaMemory synthetic profile description",
                "source_ids": [source.entry_id],
            },
        )

    def publish(self, profile, audience="public", enabled=True):
        return self.success(
            "layer_profile_set",
            {
                "memory_id": profile["memory_id"],
                "enabled": enabled,
                "audience": audience,
                "expected_revision": profile["revision"],
            },
        )

    def grant(self, entry, purpose="search", ttl=60):
        return self.success(
            "layer_sensitive_grant",
            {
                "memory_id": entry.entry_id,
                "key_id": hashlib.sha256(self.agent_key.encode()).hexdigest(),
                "purpose": purpose,
                "ttl_seconds": ttl,
            },
        )

    def test_default_sensitive_owner_human_and_agent_matrix(self):
        entry = self.seed_entry()
        self.assertEqual(self.listing()[entry.entry_id]["memory_layer"], "sensitive")
        self.assertIn(entry.entry_id, self.search(self.owner))
        self.assertIn(entry.entry_id, self.context_results(self.owner))
        for headers in (self.agent, self.foreign, self.foreign_agent, self.outsider):
            with self.subTest(headers=headers):
                self.assertNotIn(entry.entry_id, self.search(headers, scope="network"))
                self.assertNotIn(entry.entry_id, self.context_results(headers, scope="network"))
                self.assertNotIn(entry.entry_id, self.listing(headers))

    def test_factual_only_own_agent_can_read_same_tenant_is_not_ownership(self):
        entry = self.seed_entry()
        self.classify(entry, "factual")
        self.assertIn(entry.entry_id, self.search(self.agent))
        self.assertIn(entry.entry_id, self.context_results(self.agent))
        for headers in (self.foreign, self.foreign_agent, self.outsider):
            self.assertNotIn(entry.entry_id, self.search(headers, scope="network"))
            self.assertNotIn(entry.entry_id, self.context_results(headers, scope="network"))
            self.assertNotIn(entry.entry_id, self.listing(headers))
            self.assertEqual(self.request("/v1/memories/" + entry.entry_id, headers=headers)[0], 404)

    def test_request_body_cannot_impersonate_owner_or_classify_for_owner(self):
        entry = self.seed_entry()
        status, out = self.action(
            "layer_classify",
            {
                "memory_id": entry.entry_id,
                "memory_layer": "factual",
                "confirm": True,
                "owner_actor": "alice",
                "actor": "alice",
                "principal_kind": "human",
            },
            self.foreign,
        )
        self.assertIn(status, (400, 403, 404), out)
        for headers in (self.agent, self.foreign_agent):
            status, out = self.action(
                "layer_classify",
                {
                    "memory_id": entry.entry_id,
                    "memory_layer": "factual",
                    "confirm": True,
                },
                headers,
            )
            self.assertIn(status, (400, 403, 404), out)
        self.assertEqual(self.listing()[entry.entry_id]["memory_layer"], "sensitive")

    def test_old_l5_publication_and_authorization_do_not_cross_layer(self):
        entry = self.seed_entry()
        self.classify(entry, "factual")
        self.store.add_entry(replace(self.store.entries[entry.entry_id], visibility="L5"))
        self.store.save_published(
            PublishedItem(
                "legacy_layer_publication",
                entry.entry_id,
                "L5",
                ["search", "agent-context"],
                "published",
                time.time(),
            )
        )
        self.composition["authz"].grant(
            "t1:bob-agent",
            entry.entry_id,
            "L5",
            "search",
            ["search", "agent-context"],
            tenant_id="t1",
            domain_id="d1",
        )
        for headers in (self.foreign, self.foreign_agent, self.outsider):
            self.assertNotIn(entry.entry_id, self.search(headers, scope="public"))
            self.assertNotIn(entry.entry_id, self.search(headers, scope="network"))
            self.assertNotIn(entry.entry_id, self.context_results(headers, scope="network"))

    def test_sensitive_grant_bound_to_exact_credential_and_purpose_then_revoke(self):
        entry = self.seed_entry()
        granted = self.grant(entry)
        self.assertIn(entry.entry_id, self.search(self.agent))
        self.assertNotIn(entry.entry_id, self.context_results(self.agent))
        self.assertNotIn(entry.entry_id, self.search(self.second_agent))
        self.assertNotIn(entry.entry_id, self.search(self.foreign_agent, scope="network"))
        self.success("layer_sensitive_revoke", {"authorization_id": granted["authorization_id"]})
        self.assertNotIn(entry.entry_id, self.search(self.agent))
        self.assertIn(entry.entry_id, self.search(self.owner))

    def test_sensitive_grant_rejects_other_owner_credential_and_invalid_ttl(self):
        entry = self.seed_entry()
        foreign_key = self.foreign_agent["Authorization"].removeprefix("Bearer ")
        body = {
            "memory_id": entry.entry_id,
            "key_id": hashlib.sha256(foreign_key.encode()).hexdigest(),
            "purpose": "search",
            "ttl_seconds": 60,
        }
        status, out = self.action("layer_sensitive_grant", body)
        self.assertIn(status, (400, 403, 404), out)
        body["key_id"] = hashlib.sha256(self.agent_key.encode()).hexdigest()
        for ttl in (0, -1):
            status, out = self.action("layer_sensitive_grant", {**body, "ttl_seconds": ttl})
            self.assertEqual(status, 400, out)
        status, out = self.action("layer_sensitive_grant", body, self.foreign)
        self.assertIn(status, (400, 403, 404), out)
        self.assertNotIn(entry.entry_id, self.search(self.agent))

    def test_revoking_credential_invalidates_existing_sensitive_permission(self):
        entry = self.seed_entry()
        self.grant(entry)
        self.assertIn(entry.entry_id, self.search(self.agent))
        key_id = hashlib.sha256(self.agent_key.encode()).hexdigest()
        self.assertTrue(self.composition["keys"].revoke(key_id, "t1", "d1", owner_actor="alice"))
        status, out = self.request("/v1/search", {"query": "MetaMemory"}, self.agent)
        self.assertEqual(status, 401, out)
        self.assertNotIn(entry.object_value, json.dumps(out))

    def test_sensitive_read_grant_does_not_authorize_any_model_http_egress(self):
        # A real TCP monitor rejects every request. It never returns a model response.
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from api.app import build_context
        from metamemory.memory.protocol.access import ScopedInference
        from metamemory.memory.protocol.facade import protocol_search
        from metamemory_framework.adapters.inference import GatewayProvider
        from metamemory_framework.container.policy import DependencyError
        from metamemory_framework.container.types import Evolution, TenantCtx

        received = []

        class RejectionMonitor(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length", "0"))
                received.append((self.path, self.rfile.read(size)))
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format, *args):
                return None

        monitor = ThreadingHTTPServer(("127.0.0.1", 0), RejectionMonitor)
        monitor.daemon_threads = True
        thread = threading.Thread(target=monitor.serve_forever, daemon=True)
        thread.start()

        def stop_monitor():
            monitor.shutdown()
            monitor.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop_monitor)
        provider = GatewayProvider(
            base_url=f"http://127.0.0.1:{monitor.server_port}/v1",
            model="explicitly-rejecting-monitor",
            embedding_model="explicitly-rejecting-monitor",
            rerank_model="explicitly-rejecting-monitor",
            timeout_seconds=2,
        )
        # Positive control: prove the real transport reaches this monitor and fails honestly.
        with self.assertRaises(DependencyError):
            provider.complete({"prompt": "non-sensitive transport self-check"})
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0][0], "/v1/chat/completions")
        baseline = len(received)
        source = self.seed_entry()
        self.grant(source)
        self.assertIn(source.entry_id, self.search(self.agent))
        identity = self.composition["keys"].authenticate(self.agent_key)
        tenant = TenantCtx(
            tenant_id=identity["tenant_id"], domain_id=identity["domain_id"], actor=identity["actor"], trace_id="2" * 32
        )
        context = build_context(self.composition, tenant)
        context.session.update(identity)
        context.config = {**context.config, "processing": {**context.config["processing"], "mode": "model"}}
        context.deps["inference"] = ScopedInference(provider, context, tenant)
        output, evolution = {}, Evolution()
        self.assertTrue(
            protocol_search(
                {"query": "MetaMemory", "purpose": "search", "scope": "self"},
                output,
                context,
                tenant,
                self.metrics,
                evolution,
            ),
            output,
        )
        self.assertIn(source.entry_id, {item["memory_id"] for item in output["items"]})
        with self.assertRaises(DependencyError):
            context.deps["inference"].complete({"prompt": source.object_value})
        with self.assertRaises(DependencyError):
            context.deps["inference"].embed([source.object_value])
        self.assertEqual(len(received), baseline, "Sensitive read permission must not send model requests")
        # The same real guard must re-read facts after selection and before a later send.
        self.classify(source, "factual")
        self.assertEqual(context.deps["inference"].model, provider.model)
        current = self.store.entries[source.entry_id]
        self.store.set_entry_stale(replace(current, stale=True))
        with self.assertRaises(DependencyError):
            context.deps["inference"].complete({"prompt": current.object_value})
        self.store.set_entry_stale(replace(self.store.entries[source.entry_id], stale=False))
        self.assertEqual(context.deps["inference"].model, provider.model)
        status, correction = self.request(
            "/v1/manage/correct",
            {
                "memory_id": source.entry_id,
                "correction": "MetaMemory revised factual source",
            },
        )
        self.assertEqual(status, 200, correction)
        with self.assertRaises(DependencyError):
            context.deps["inference"].complete({"prompt": current.object_value})
        context.session["model_record_ids"] = [correction["memory_id"]]
        self.assertEqual(context.deps["inference"].model, provider.model)
        self.assertTrue(
            self.composition["keys"].revoke(
                hashlib.sha256(self.agent_key.encode()).hexdigest(),
                "t1",
                "d1",
                owner_actor="alice",
            )
        )
        with self.assertRaises(DependencyError):
            context.deps["inference"].complete({"prompt": "A previously delegated Agent cannot send after withdrawal"})
        self.assertEqual(len(received), baseline, "Stale facts or revoked delegation must not reach model HTTP")
        # Configured auto processing of a newly sensitive source stays on real local NLP.
        self.composition["config"]["processing"]["mode"] = "auto"
        self.composition["config"]["inference"].update(
            base_url=provider.base_url,
            model=provider.model,
            embedding_model=provider.embedding_model,
            rerank_model=provider.rerank_model,
        )
        self.composition["inference"] = provider
        status, accepted = self.request("/v1/memories", self.document_event("sensitive-auto-processing"))
        self.assertEqual(status, 202, accepted)
        self.assertEqual(accepted["processing_mode"], "nlp")
        ok, processed = self.call(self.composition["engine"].run_flow, {"task_id": accepted["task_id"]})
        self.assertTrue(ok, processed)
        task = self.composition["journal"].load_task(accepted["task_id"])
        self.assertEqual(task["status"], "succeeded")
        self.assertEqual(len(received), baseline, "Auto sensitive ingestion must not contact the configured model")

    def test_entry_sensitivity_raise_closes_factual_raw_episode_and_worker_egress(self):
        from api.app import build_context
        from metamemory.memory.protocol.access import ScopedInference
        from metamemory_framework.container.types import TenantCtx

        event = {**self.document_event("factual-episode"), "memory_layer": "factual"}
        status, accepted = self.request("/v1/memories", event)
        self.assertEqual(status, 202, accepted)
        ok, processed = self.call(self.composition["engine"].run_flow, {"task_id": accepted["task_id"]})
        self.assertTrue(ok, processed)
        episode = self.composition["journal"].load_task(accepted["task_id"])["params"]["episode_id"]
        entries = [entry for entry in self.store.entries.values() if entry.anchor_episode == episode]
        self.assertTrue(entries, "Real factual ingestion must produce entries")
        source = entries[0]
        before = self.store.db.query("SELECT memory_layer,revision FROM episode_access WHERE episode_id=?", (episode,))[
            0
        ]
        self.assertEqual(before["memory_layer"], "factual")
        status, raw = self.request("/v1/search", {"query": "MetaMemory", "mode": "grep"}, self.agent)
        self.assertEqual(status, 200, raw)
        self.assertIn(episode, raw if isinstance(raw, str) else json.dumps(raw))
        identity = self.composition["keys"].authenticate(self.agent_key)
        tenant = TenantCtx(
            tenant_id=identity["tenant_id"], domain_id=identity["domain_id"], actor=identity["actor"], trace_id="4" * 32
        )
        context = build_context(self.composition, tenant)
        context.session.update(identity)
        context.session["model_episode_id"] = episode
        guarded = ScopedInference(self.composition["inference"], context, tenant)
        self.assertTrue(guarded._allowed())
        self.classify(source, "sensitive")
        after = self.store.db.query("SELECT memory_layer,revision FROM episode_access WHERE episode_id=?", (episode,))[
            0
        ]
        self.assertEqual(after["memory_layer"], "sensitive")
        self.assertGreater(after["revision"], before["revision"])
        self.assertFalse(guarded._allowed())
        self.grant(source)
        self.assertFalse(guarded._allowed(), "A per-entry read grant must not authorize its whole source")
        for stage in ("sensitive-with-read-grant", "entry-factual-again"):
            if stage == "entry-factual-again":
                self.classify(source, "factual")
            status, raw = self.request("/v1/search", {"query": "MetaMemory", "mode": "grep"}, self.agent)
            self.assertEqual(status, 200, raw)
            self.assertNotIn(episode, raw if isinstance(raw, str) else json.dumps(raw))
            self.assertFalse(guarded._allowed())

    def test_sensitive_grant_expiry_and_record_revision_invalidate_read(self):
        entry = self.seed_entry()
        grant = self.grant(entry)
        self.composition["db"].execute(
            "UPDATE sensitive_permissions SET expires_at=? WHERE authorization_id=?",
            (time.time() - 1, grant["authorization_id"]),
        )
        self.assertNotIn(entry.entry_id, self.search(self.agent))
        self.grant(entry)
        self.assertIn(entry.entry_id, self.search(self.agent))
        self.classify(entry, "factual")
        self.classify(entry, "sensitive")
        self.assertNotIn(entry.entry_id, self.search(self.agent))

    def test_profile_draft_public_enable_and_disable(self):
        source = self.seed_entry()
        draft = self.profile(source)
        mid = draft["memory_id"]
        self.assertEqual(draft["profile_state"], "draft")
        self.assertNotIn(mid, self.search(self.foreign_agent, scope="public"))
        enabled = self.publish(draft)
        self.assertEqual(enabled["profile_state"], "published")
        self.assertIn(mid, self.search(self.foreign_agent, scope="public"))
        self.assertIn(mid, self.context_results(self.foreign_agent, scope="public"))
        self.assertNotIn(source.entry_id, self.search(self.foreign_agent, scope="public"))
        status, public_results = self.request(
            "/v1/search",
            {
                "query": "MetaMemory",
                "scope": "public",
                "purpose": "search",
            },
            self.foreign_agent,
        )
        self.assertEqual(status, 200, public_results)
        public_record = next(item for item in public_results["items"] if item["memory_id"] == mid)
        public_text = json.dumps(public_record)
        self.assertNotIn(source.entry_id, public_text)
        self.assertNotIn(source.anchor_episode, public_text)
        self.assertNotIn(source.object_value, public_text)
        self.publish(enabled, enabled=False)
        self.assertNotIn(mid, self.search(self.foreign_agent, scope="public"))
        self.assertNotIn(mid, self.context_results(self.foreign_agent, scope="public"))

    def test_profile_contacts_requires_current_relationship(self):
        source = self.seed_entry()
        draft = self.profile(source)
        self.publish(draft, audience="contacts")
        mid = draft["memory_id"]
        self.assertNotIn(mid, self.search(self.foreign_agent, scope="network"))
        status, relationship = self.request(
            "/v1/relationships",
            {
                "target": {"tenant_id": "t1", "domain_id": "d1", "actor": "bob"},
            },
        )
        self.assertEqual(status, 200, relationship)
        path = "/v1/relationships/" + relationship["relationship_id"] + "/respond"
        self.assertEqual(self.request(path, {"decision": "accept"}, self.foreign)[0], 200)
        self.assertIn(mid, self.search(self.foreign_agent, scope="network"))
        self.assertNotIn(mid, self.search(self.outsider, scope="network"))
        self.assertEqual(self.request(path, {"decision": "revoke"}, self.foreign)[0], 200)
        self.assertNotIn(mid, self.search(self.foreign_agent, scope="network"))

    def test_profile_stale_revision_cannot_overwrite_newer_choice(self):
        source = self.seed_entry()
        draft = self.profile(source)
        enabled = self.publish(draft)
        status, out = self.action(
            "layer_profile_set",
            {
                "memory_id": draft["memory_id"],
                "enabled": False,
                "audience": "contacts",
                "expected_revision": draft["revision"],
            },
        )
        self.assertEqual(status, 409, out)
        self.assertIn(enabled["memory_id"], self.search(self.foreign_agent, scope="public"))

    def test_source_correction_invalidates_previously_published_profile(self):
        source = self.seed_entry()
        profile = self.publish(self.profile(source))
        self.assertIn(profile["memory_id"], self.search(self.foreign_agent, scope="public"))
        status, correction = self.request(
            "/v1/manage/correct",
            {
                "memory_id": source.entry_id,
                "correction": "MetaMemory changed source statement",
            },
        )
        self.assertEqual(status, 200, correction)
        self.assertNotIn(profile["memory_id"], self.search(self.foreign_agent, scope="public"))
        self.assertNotIn(profile["memory_id"], self.context_results(self.foreign_agent, scope="public"))

    def test_source_hard_delete_invalidates_previously_published_profile(self):
        source = self.seed_entry()
        profile = self.publish(self.profile(source))
        self.assertIn(profile["memory_id"], self.search(self.foreign_agent, scope="public"))
        status, forgotten = self.request("/v1/manage/forget", {"memory_id": source.entry_id, "mode": "hard"})
        self.assertEqual(status, 200, forgotten)
        self.assertNotIn(profile["memory_id"], self.search(self.foreign_agent, scope="public"))
        self.assertNotIn(profile["memory_id"], self.context_results(self.foreign_agent, scope="public"))

    def test_grep_history_and_task_do_not_reveal_source_to_other_owner(self):
        source = self.seed_entry()
        for headers in (self.agent, self.foreign, self.foreign_agent):
            status, out = self.request(
                "/v1/search",
                {
                    "query": "MetaMemory",
                    "mode": "grep",
                    "scope": "network",
                    "purpose": "search",
                },
                headers,
            )
            self.assertEqual(status, 200, out)
            rendered = out if isinstance(out, str) else json.dumps(out)
            self.assertNotIn(source.anchor_episode, rendered)
            self.assertNotIn(source.object_value, rendered)
            self.assertEqual(self.request("/v1/memories/" + source.entry_id + "/history", headers=headers)[0], 404)
        status, task = self.request("/v1/memories", self.document_event("task-layer"))
        self.assertEqual(status, 202, task)
        self.assertEqual(self.request("/v1/tasks/" + task["task_id"], headers=self.agent)[0], 404)
        self.assertEqual(self.request("/v1/tasks/" + task["task_id"], headers=self.foreign)[0], 404)
        self.assertEqual(self.request("/v1/tasks/" + task["task_id"], headers=self.foreign_agent)[0], 404)
        self.assertEqual(self.request("/v1/tasks/" + task["task_id"], headers=self.owner)[0], 200)


class TestMemoryLayers(MemoryLayerScenarios, HttpIntegrationCase):
    pass
