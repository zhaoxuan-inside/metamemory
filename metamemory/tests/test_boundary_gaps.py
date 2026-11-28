"""对外授权与真实部署边界。"""

import base64
import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common import IntegrationCase

from api.oauth import OAuthError, exchange_token, issue_authorization_code
from metamemory_framework.notify.notify import NotifyFanout, OutboxNotifier, ProgressBus, WebhookDispatcher
from metamemory_framework.stores.sqlite_impl import sign_webhook


class TestOAuth(IntegrationCase):
    def test_pkce_issues_real_key_and_rejects_code_reuse(self):
        verifier = "v" * 64
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        identity = {"tenant_id": self.tenant.tenant_id, "domain_id": self.tenant.domain_id, "actor": self.tenant.actor}
        out = issue_authorization_code(
            self.composition, "test-client", challenge, "http://localhost/callback", identity
        )
        token = exchange_token(
            self.composition, "authorization_code", out["code"], verifier, "test-client", "http://localhost/callback"
        )
        identity = self.composition["keys"].authenticate(token["access_token"])
        self.assertEqual(identity["role"], "agent")
        self.assertEqual(identity["principal_kind"], "agent")
        self.assertEqual(identity["owner_actor"], self.tenant.actor)
        self.assertEqual(identity["credential_id"], hashlib.sha256(token["access_token"].encode()).hexdigest())
        with self.assertRaises(OAuthError):
            exchange_token(
                self.composition,
                "authorization_code",
                out["code"],
                verifier,
                "test-client",
                "http://localhost/callback",
            )


class TestPolicyCallCache(IntegrationCase):
    """Actual SQLite/cache isolation; the sentinel is not a model response or quality fixture."""

    def context_for(self, key, memory_id):
        from api.app import bind_inference_scope, build_context
        from metamemory_framework.security.context import make_tenant

        identity = self.composition["keys"].authenticate(key)
        tenant = make_tenant(identity["tenant_id"], identity["domain_id"], identity["actor"])
        context = build_context(self.composition, tenant)
        context.session.update(identity)
        context.session["model_record_ids"] = [memory_id]
        bind_inference_scope(self.composition, context, tenant)
        return context

    def test_cache_bound_to_credential_owner_domain_and_live_source(self):
        from metamemory.memory.protocol.layers import layer_classify

        entry = self.seed_entry()
        self.assertTrue(
            self.call(
                layer_classify,
                {
                    "memory_id": entry.entry_id,
                    "memory_layer": "factual",
                    "confirm": True,
                },
            )[0]
        )
        keys = self.composition["keys"]
        first = keys.create("t1", "d1", "agent", role="agent", owner_actor="alice")
        second = keys.create("t1", "d1", "agent", role="agent", owner_actor="alice")
        other = keys.create("t1", "d1", "other", role="agent", owner_actor="bob")
        domain = keys.create("t1", "d2", "agent", role="agent", owner_actor="alice")
        context = self.context_for(first, entry.entry_id)
        cache = context.deps["call_cache"]
        cache.store("sentinel", "input", "v1", {"cache_test_sentinel": True})
        self.assertEqual(cache.lookup("sentinel", "input", "v1"), {"cache_test_sentinel": True})
        for key in (second, other, domain):
            with self.subTest(credential=keys.authenticate(key)["credential_id"]):
                self.assertIsNone(
                    self.context_for(key, entry.entry_id).deps["call_cache"].lookup("sentinel", "input", "v1")
                )
        self.assertTrue(
            self.call(
                layer_classify,
                {
                    "memory_id": entry.entry_id,
                    "memory_layer": "sensitive",
                    "confirm": True,
                },
            )[0]
        )
        self.assertIsNone(cache.lookup("sentinel", "input", "v1"))
        self.assertTrue(
            self.call(
                layer_classify,
                {
                    "memory_id": entry.entry_id,
                    "memory_layer": "factual",
                    "confirm": True,
                },
            )[0]
        )
        self.assertTrue(keys.revoke(keys.authenticate(first)["credential_id"], "t1", "d1", "alice"))
        self.assertIsNone(cache.lookup("sentinel", "input", "v1"))

    def test_factual_episode_does_not_authorize_sensitive_or_other_owner_record(self):
        from metamemory.memory.ingest.fastpath import fastpath_store
        from metamemory.memory.protocol.layers import layer_classify

        entry = self.seed_entry()
        other = self.seed_entry()
        self.assertTrue(
            self.call(
                layer_classify,
                {
                    "memory_id": other.entry_id,
                    "memory_layer": "factual",
                    "confirm": True,
                },
            )[0]
        )
        event = {**self.document_event(), "memory_layer": "factual"}
        ok, accepted = self.call(fastpath_store, {"event": event})
        self.assertTrue(ok)
        key = self.composition["keys"].create("t1", "d1", "agent", role="agent", owner_actor="alice")
        context = self.context_for(key, entry.entry_id)
        context.session["model_episode_id"] = accepted["episode_id"]
        self.assertFalse(context.deps["inference"]._allowed())
        context.session["model_record_ids"] = [other.entry_id]
        self.assertTrue(context.deps["inference"]._allowed())
        self.composition["db"].execute("UPDATE memory_access SET owner_actor='bob' WHERE entry_id=?", (other.entry_id,))
        self.assertFalse(context.deps["inference"]._allowed())


class TestWebhookPrivacy(IntegrationCase):
    def start_receiver(self, statuses):
        self.received = []
        received = self.received
        remaining = iter(statuses)

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((body, self.headers.get("X-MetaMemory-Signature")))
                self.send_response(next(remaining, 204))
                self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return "http://127.0.0.1:" + str(server.server_port) + "/progress"

    def assert_safe_delivery(self, body, signature, secret):
        self.assertNotIn(b"private-memory-secret", body)
        self.assertLessEqual(set(json.loads(body)), {"task_id", "status", "node_id"})
        self.assertTrue(hmac.compare_digest(signature, sign_webhook(body, secret)))

    def event(self):
        return {
            "task_id": "task_privacy",
            "node_id": "extract",
            "status": "succeeded",
            "payload": {"content": "private-memory-secret"},
            "error": "private-memory-secret",
        }

    def test_new_callback_is_sanitized_without_changing_internal_notifications(self):
        secret = "webhook-test-key"
        dispatcher = WebhookDispatcher(self.composition["db"], self.start_receiver([204]), secret)
        bus, outbox = ProgressBus(), OutboxNotifier(self.composition["db"])
        NotifyFanout(bus, outbox, dispatcher).progress(self.event())
        self.assertEqual(bus.recent()[0]["payload"]["content"], "private-memory-secret")
        internal = json.loads(self.composition["db"].query("SELECT payload FROM outbox_events")[0]["payload"])
        self.assertEqual(internal["payload"]["content"], "private-memory-secret")
        queued = self.composition["db"].query("SELECT payload,signature FROM webhook_deliveries")[0]
        self.assert_safe_delivery(queued["payload"].encode(), queued["signature"], secret)
        self.assertEqual(dispatcher.deliver_pending(), {"delivered": 1, "retry": 0, "dead": 0})
        self.assertEqual(len(self.received), 1)
        self.assert_safe_delivery(*self.received[0], secret)

    def test_legacy_queue_is_sanitized_resigned_and_retried_without_rewriting_history(self):
        secret = "rotated-test-key"
        url = self.start_receiver([503, 204])
        dispatcher = WebhookDispatcher(self.composition["db"], url, secret, max_attempts=2)
        original = json.dumps(self.event())
        self.composition["db"].execute(
            "INSERT INTO webhook_deliveries(url,payload,signature,attempts,status,created_at) "
            "VALUES(?,?,?,0,'pending',?)",
            (url, original, "old-signature", "2026-11-14T00:00:00Z"),
        )
        self.assertEqual(dispatcher.deliver_pending(), {"delivered": 0, "retry": 1, "dead": 0})
        row = self.composition["db"].query("SELECT * FROM webhook_deliveries")[0]
        self.assertEqual(row["payload"], original)
        self.assertEqual(row["signature"], "old-signature")
        self.assertEqual(row["attempts"], 1)
        self.assertGreater(row["next_retry_at"], time.time())
        self.assertEqual(dispatcher.deliver_pending(), {"delivered": 0, "retry": 0, "dead": 0})
        self.composition["db"].execute("UPDATE webhook_deliveries SET next_retry_at=0")
        self.assertEqual(dispatcher.deliver_pending(), {"delivered": 1, "retry": 0, "dead": 0})
        self.assertEqual(len(self.received), 2)
        for body, signature in self.received:
            self.assert_safe_delivery(body, signature, secret)
        row = self.composition["db"].query("SELECT * FROM webhook_deliveries")[0]
        self.assertEqual(row["attempts"], 2)
        self.assertEqual(row["status"], "delivered")
        self.assertEqual(row["payload"], original)

    def test_failure_limit_still_marks_sanitized_delivery_dead(self):
        secret = "webhook-test-key"
        dispatcher = WebhookDispatcher(self.composition["db"], self.start_receiver([503, 503]), secret, max_attempts=2)
        dispatcher.progress(self.event())
        self.assertEqual(dispatcher.deliver_pending()["retry"], 1)
        self.composition["db"].execute("UPDATE webhook_deliveries SET next_retry_at=0")
        self.assertEqual(dispatcher.deliver_pending()["dead"], 1)
        row = self.composition["db"].query("SELECT status,attempts FROM webhook_deliveries")[0]
        self.assertEqual((row["status"], row["attempts"]), ("dead", 2))
        for body, signature in self.received:
            self.assert_safe_delivery(body, signature, secret)
