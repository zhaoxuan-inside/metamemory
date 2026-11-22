"""Real local browser authentication and bounded job authorization integration.

All identities and content are explicit synthetic fixtures. No model success is simulated.
"""

import copy
import hashlib
import http.cookiejar
import json
import urllib.error
import urllib.request
import uuid
from dataclasses import replace

from common import HttpIntegrationCase


class BrowserClient:
    """A real CookieJar client; browser secrets stay in cookies, CSRF only in client memory."""

    def __init__(self, base):
        self.base, self.csrf = base, None
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(self.jar)
        )

    def request(self, path, body=None, *, method=None, csrf=True, origin=None, headers=None):
        extra = {"Accept": "application/json", "Origin": self.base if origin is None else origin}
        if body is not None:
            extra["Content-Type"] = "application/json"
        if csrf and self.csrf:
            extra["X-CSRF-Token"] = self.csrf
        extra.update(headers or {})
        request = urllib.request.Request(
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers=extra,
            method=method,
        )
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read()
            media = response.headers.get("Content-Type", "").split(";", 1)[0]
            result = json.loads(raw) if media == "application/json" or media.endswith("+json") else raw.decode()
            return response.status, result, response.headers

    def challenge(self):
        status, data, headers = self.request("/v1/auth/challenge")
        if status != 200:
            raise AssertionError((status, data))
        self.csrf = data["csrf_token"]
        return data, headers

    def cookie(self, name):
        return next((cookie.value for cookie in self.jar if cookie.name == name), None)


class AccountScenarios:
    PASSWORD = "Correct horse account fixture 57!"
    NEW_PASSWORD = "A changed account fixture password 89!"

    def browser(self):
        return BrowserClient(self.base)

    def register(self, browser, username=None):
        username = username or "acct-" + uuid.uuid4().hex[:12]
        browser.challenge()
        status, data, headers = browser.request(
            "/v1/auth/register",
            {
                "username": username,
                "password": self.PASSWORD,
            },
        )
        self.assertEqual(status, 200, data)
        browser.csrf = data["csrf_token"]
        self.assertEqual(data["user"]["username"], username.lower())
        self.assertNotIn("cookie_value", data)
        self.assertNotIn("credential_id", data["identity"])
        self.assertTrue(browser.cookie("mm_session"))
        self.assertIn("HttpOnly", "; ".join(headers.get_all("Set-Cookie", [])))
        self.assertIn("SameSite=Strict", "; ".join(headers.get_all("Set-Cookie", [])))
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        return data

    def login(self, browser, username, password=None):
        browser.challenge()
        status, data, _ = browser.request(
            "/v1/auth/login",
            {
                "username": username,
                "password": password or self.PASSWORD,
            },
        )
        self.assertEqual(status, 200, data)
        browser.csrf = data["csrf_token"]
        return data

    def task(self, browser, suffix="", content=None):
        event = self.document_event(suffix)
        event["content"] = f"Accountjobfixture {suffix} 我记录产品设计讨论。下一次联系需要完整上下文。"  # chg-012 近重复折叠：逐任务唯一内容
        if content is not None:
            event["content"] = content
        status, accepted, _ = browser.request("/v1/memories", event)
        self.assertEqual(status, 202, accepted)
        self.assertEqual(accepted["processing_mode"], "nlp")
        return accepted["task_id"]

    def receipt(self, tid):
        rows = self.composition["db"].query("SELECT * FROM task_authorizations WHERE task_id=?", (tid,))
        self.assertEqual(len(rows), 1)
        return dict(rows[0])

    def validate(self, tid, **kwargs):
        return self.composition["jobs"].validate(self.composition["journal"].load_task(tid), **kwargs)

    def test_browser_challenge_csrf_identity_sessions_and_agent_independence(self):
        first = self.browser()
        status, _, _ = first.request("/v1/auth/register", {"username": "no-challenge", "password": self.PASSWORD})
        self.assertIn(status, (400, 403))
        first.challenge()
        status, _, _ = first.request(
            "/v1/auth/register",
            {
                "username": "cross-site",
                "password": self.PASSWORD,
            },
            origin="https://different-origin.invalid",
        )
        self.assertEqual(status, 403)
        account = self.register(first)
        identity, username = account["identity"], account["user"]["username"]
        status, public_identity, _ = first.request("/v1/identity")
        self.assertEqual(status, 200)
        self.assertNotIn("credential_id", public_identity)
        self.assertNotIn("web_session_id", public_identity)
        for invalid_username in (username, "unknown-" + uuid.uuid4().hex[:8]):
            first.challenge()
            rejected, _, _ = first.request(
                "/v1/auth/login", {"username": invalid_username, "password": "An incorrect fixture password"}
            )
            self.assertEqual(rejected, 401)
        # Failed login does not replace the existing valid Cookie or its session CSRF.
        first.csrf = account["csrf_token"]

        second = self.browser()
        again = self.login(second, username.upper())
        self.assertEqual(again["identity"], identity)
        self.assertNotEqual(first.cookie("mm_session"), second.cookie("mm_session"))
        status, _, _ = first.request("/v1/keys", {"role": "agent", "note": "csrf rejected"}, csrf=False)
        self.assertEqual(status, 403)
        status, key, _ = first.request("/v1/keys", {"role": "agent", "note": "account fixture"})
        self.assertEqual(status, 200, key)
        self.assertTrue(key["key"])
        self.assertTrue(key["key_id"])
        agent_headers = {"Authorization": "Bearer " + key["key"]}
        status, agent_identity = self.request("/v1/identity", headers=agent_headers)
        self.assertEqual(status, 200, agent_identity)
        serialized = json.dumps(agent_identity)
        self.assertIn(identity["owner_actor"], serialized)
        self.assertNotEqual(agent_identity.get("actor"), identity["actor"])
        status, keys, _ = first.request("/v1/keys")
        self.assertEqual(status, 200, keys)
        self.assertNotIn(key["key"], json.dumps(keys))
        self.assertNotIn(first.cookie("mm_session"), json.dumps(keys))
        status, _, _ = first.request("/v1/keys", {"role": "admin"})
        self.assertIn(status, (400, 403))
        status, _, _ = first.request("/v1/identity", headers=agent_headers)
        self.assertIn(status, (400, 401, 403), "Mixed Cookie and Bearer must not silently select authority")
        status, _, _ = first.request("/v1/auth/logout", {})
        self.assertEqual(status, 200)
        self.assertEqual(first.request("/v1/auth/session")[0], 401)
        self.assertEqual(second.request("/v1/auth/session")[0], 200)
        self.assertEqual(self.request("/v1/identity", headers=agent_headers)[0], 200)
        third = self.browser()
        self.login(third, username)
        self.assertEqual(second.request("/v1/auth/logout-all", {})[0], 200)
        self.assertEqual(second.request("/v1/auth/session")[0], 401)
        self.assertEqual(third.request("/v1/auth/session")[0], 401)
        self.assertEqual(self.request("/v1/identity", headers=agent_headers)[0], 200)

    def test_accounts_operator_and_private_credential_boundaries(self):
        browser, stranger = self.browser(), self.browser()
        account, other = self.register(browser), self.register(stranger)
        self.assertNotEqual(account["identity"]["tenant_id"], other["identity"]["tenant_id"])
        identity = account["identity"]
        for path in ("/v1/metrics", "/v1/audit/verify"):
            self.assertEqual(browser.request(path)[0], 403)
            self.assertEqual(self.request(path)[0], 403, "Legacy admin is not automatically operator")
        cli_id = hashlib.sha256(self.api_key.encode()).hexdigest()
        self.composition["keys"].grant_operator(cli_id)
        self.assertEqual(self.request("/v1/metrics")[0], 200)
        self.assertEqual(browser.request("/v1/metrics")[0], 403)
        status, private, _ = browser.request("/v1/keys", {"role": "agent", "credential_kind": "task"})
        self.assertIn(status, (200, 400, 403), private)
        if status == 200:
            self.assertEqual(self.composition["keys"].authenticate(private["key"])["credential_kind"], "api")
        for kind in ("browser", "task"):
            token = self.composition["keys"].create(
                identity["tenant_id"],
                identity["domain_id"],
                identity["owner_actor"],
                role="admin",
                owner_actor=identity["owner_actor"],
                credential_kind=kind,
            )
            self.assertIsNone(self.composition["keys"].authenticate(token))
            self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + token})[0], 401)
        status, _, _ = browser.request(
            "/v1/identity", headers={"Authorization": "Bearer " + browser.cookie("mm_session")}
        )
        self.assertIn(status, (400, 401, 403))
        status, created, _ = browser.request("/v1/keys", {"role": "agent", "note": "owner-only"})
        self.assertEqual(status, 200, created)
        status, _, _ = stranger.request("/v1/keys/" + created["key_id"], {}, method="DELETE")
        self.assertIn(status, (403, 404))
        self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + created["key"]})[0], 200)
        self.assertEqual(browser.request("/v1/keys/" + created["key_id"], {}, method="DELETE")[0], 200)
        self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + created["key"]})[0], 401)
        # Profiles remain readable through their explicit presentation rule, not account admin rights.
        status, draft, _ = browser.request(
            "/v1/protocol",
            {
                "action": "layer_profile_create",
                "body": {
                    "content": "accountpublicfixture independently written profile",
                    "source_ids": [],
                },
            },
        )
        self.assertEqual(status, 200, draft)
        status, published, _ = browser.request(
            "/v1/protocol",
            {
                "action": "layer_profile_set",
                "body": {
                    "memory_id": draft["memory_id"],
                    "enabled": True,
                    "audience": "public",
                    "expected_revision": draft["revision"],
                },
            },
        )
        self.assertEqual(status, 200, published)
        status, found, _ = stranger.request("/v1/search", {"query": "accountpublicfixture", "scope": "public"})
        self.assertEqual(status, 200, found)
        self.assertIn(draft["memory_id"], {item["memory_id"] for item in found["items"]})
        # A disabled account loses a live session without relying on browser-side cleanup.
        self.composition["db"].execute(
            "UPDATE accounts SET status='disabled' WHERE tenant_id=?", (identity["tenant_id"],)
        )
        self.assertEqual(browser.request("/v1/auth/session")[0], 401)
        self.assertEqual(browser.request("/v1/protocol", {"action": "layer_list", "body": {}})[0], 401)
        status, found, _ = stranger.request("/v1/search", {"query": "accountpublicfixture", "scope": "public"})
        self.assertEqual(status, 200, found)
        self.assertNotIn(draft["memory_id"], {item["memory_id"] for item in found["items"]})

    def test_kdf_capacity_rates_and_lease_ownership_are_shared_between_real_instances(self):
        import time

        import bootstrap
        from metamemory.config import MetaMemoryConfig
        from metamemory_framework.security.accounts import AccountAuth, AccountError

        other = bootstrap.build_composition(config=MetaMemoryConfig.from_dict(self.composition["config"]))
        self.addCleanup(bootstrap.close_composition, other)
        first, second = self.composition["accounts"], other["accounts"]
        with first._kdf_lease(), second._kdf_lease():
            with self.assertRaises(AccountError) as busy:
                with second._kdf_lease():
                    self.fail("A third lease exceeded the real shared two-slot KDF budget")
            self.assertEqual(busy.exception.status, 429)
        self.assertEqual(
            self.composition["db"].query("SELECT COUNT(*) AS n FROM auth_kdf_slots WHERE lease_owner IS NOT NULL")[0][
                "n"
            ],
            0,
        )
        conflicting = copy.deepcopy(self.composition["config"])
        conflicting["auth"]["kdf_parallelism"] = 1
        incompatible = AccountAuth(other["db"], other["keys"], conflicting)
        with self.assertRaises(AccountError) as mismatch:
            with incompatible._kdf_lease():
                self.fail("An incompatible per-process KDF budget must fail closed")
        self.assertEqual(mismatch.exception.status, 503)
        old = first._kdf_lease()
        old.__enter__()
        held = self.composition["db"].query(
            "SELECT slot_id,lease_owner FROM auth_kdf_slots WHERE lease_owner IS NOT NULL"
        )[0]
        self.composition["db"].execute(
            "UPDATE auth_kdf_slots SET expires_at=? WHERE slot_id=?", (time.time() - 1, held["slot_id"])
        )
        replacement = second._kdf_lease()
        replacement.__enter__()
        try:
            taken = other["db"].query("SELECT lease_owner FROM auth_kdf_slots WHERE slot_id=?", (held["slot_id"],))[0][
                "lease_owner"
            ]
            self.assertNotEqual(taken, held["lease_owner"])
            with self.assertRaises(AccountError) as lost:
                old.__exit__(None, None, None)
            self.assertEqual(lost.exception.code, "KDF_LEASE_LOST")
            self.assertEqual(
                other["db"].query("SELECT lease_owner FROM auth_kdf_slots WHERE slot_id=?", (held["slot_id"],))[0][
                    "lease_owner"
                ],
                taken,
            )
        finally:
            replacement.__exit__(None, None, None)
        first._rate("independent-fixture", "shared-identity", 2)
        second._rate("independent-fixture", "shared-identity", 2)
        with self.assertRaises(AccountError) as limited:
            first._rate("independent-fixture", "shared-identity", 2)
        self.assertEqual(limited.exception.status, 429)
        second._rate("independent-fixture", "unrelated-identity", 2)

    def test_idle_absolute_expiry_and_logout_invalidate_preexisting_sql_and_model_context(self):
        import time

        from api.app import build_context
        from metamemory.protocol.access import ScopedInference, scope_for
        from metamemory_framework.container.types import TenantCtx

        browser = self.browser()
        account = self.register(browser)
        tid = self.task(browser, "session-live-boundary")
        self.composition["worker"]._process_task(tid)
        self.assertEqual(self.composition["journal"].load_task(tid)["status"], "succeeded")
        source_id = self.receipt(tid)["source_id"]
        entries = [e for e in self.store.entries.values() if e.anchor_episode == source_id]
        self.assertTrue(entries)
        mid = entries[0].entry_id
        status, changed, _ = browser.request(
            "/v1/protocol",
            {
                "action": "layer_classify",
                "body": {
                    "memory_id": mid,
                    "memory_layer": "factual",
                    "confirm": True,
                },
            },
        )
        self.assertEqual(status, 200, changed)
        for boundary in ("idle_expires_at", "absolute_expires_at", "logout"):
            if boundary != "idle_expires_at":
                self.login(browser, account["user"]["username"])
            raw_cookie = browser.cookie("mm_session")
            identity = self.composition["accounts"].resolve_session(raw_cookie, touch=False)
            self.assertIsNotNone(identity)
            tenant = TenantCtx(
                tenant_id=identity["tenant_id"],
                domain_id=identity["domain_id"],
                actor=identity["actor"],
                trace_id="5" * 32,
            )
            context = build_context(self.composition, tenant)
            context.session.update(identity)
            context.session["model_record_ids"] = [mid]
            old_scope = scope_for(context, tenant, "self", "search")
            guard = ScopedInference(self.composition["inference"], context, tenant)
            query, args = old_scope.predicate()
            self.assertTrue(
                self.store.db.query(f"SELECT 1 FROM memory_entries e WHERE e.entry_id=? AND {query}", (mid, *args))
            )
            self.assertFalse(guard._allowed(), "Local browser processing never authorizes external model egress")
            if boundary == "logout":
                self.assertEqual(browser.request("/v1/auth/logout", {})[0], 200)
            else:
                self.store.db.execute(
                    f"UPDATE browser_sessions SET {boundary}=? WHERE credential_id=?",
                    (time.time() - 1, identity["credential_id"]),
                )
            # Reuse the original policy object and context, not a freshly rejected HTTP identity.
            query, args = old_scope.predicate()
            self.assertEqual(
                self.store.db.query(f"SELECT 1 FROM memory_entries e WHERE e.entry_id=? AND {query}", (mid, *args)), []
            )
            self.assertFalse(guard._allowed())
            self.assertIsNone(self.composition["accounts"].resolve_session(raw_cookie, touch=False))
            self.assertEqual(browser.request("/v1/auth/session")[0], 401)

    def test_receipt_binds_source_version_real_input_config_and_pipeline(self):
        browser = self.browser()
        account = self.register(browser)
        identity = account["identity"]
        from metamemory_framework.security.context import make_tenant, set_tenant

        set_tenant(make_tenant(identity["tenant_id"], identity["domain_id"], identity["owner_actor"]))  # RLS：夹具直读持租户上下文
        tid = self.task(browser, "receipt-bound")
        record, receipt = self.composition["journal"].load_task(tid), self.receipt(tid)
        self.assertEqual(receipt["owner_actor"], account["identity"]["owner_actor"])
        self.assertEqual(receipt["pipeline_name"], "nlp")
        self.assertEqual(receipt["principal_kind"], "human")
        self.assertEqual(receipt["status"], "active")
        self.assertEqual(
            receipt["source_digest"],
            hashlib.sha256(self.store.episodes[receipt["source_id"]].content.encode()).hexdigest(),
        )
        self.assertTrue(json.loads(receipt["actions"]))
        for field in ("params_digest", "config_digest", "pipeline_digest"):
            self.assertEqual(len(receipt[field]), 64, field)
        self.validate(tid)
        context, _ = self.composition["worker"].context_factory(record)
        context.config["processing"]["chunk_max_chars"] += 1
        with self.assertRaises(PermissionError):
            context.session["task_authorization"](record)
        changed_record = copy.deepcopy(record)
        changed_record["params"]["normalized"]["content"] = "different in-memory task input"
        with self.assertRaises(PermissionError):
            self.composition["jobs"].validate(changed_record)
        changed_input = copy.deepcopy(record["params"])
        changed_input["normalized"]["content"] = "different actual node input"
        with self.assertRaises(PermissionError):
            self.validate(tid, input_map=changed_input)
        altered_pipeline = copy.deepcopy(self.composition["flows"]["nlp"])
        altered_pipeline.version += 1
        with self.assertRaises(PermissionError):
            self.validate(tid, pipeline=altered_pipeline)
        # Every case changes actual persisted state, validates failure, then restores only that test mutation.
        for field, value in (
            ("source_digest", "0" * 64),
            ("source_revision", receipt["source_revision"] + 1),
            ("params_digest", "0" * 64),
            ("config_digest", "0" * 64),
            ("pipeline_digest", "0" * 64),
            ("pipeline_version", receipt["pipeline_version"] + 1),
        ):
            with self.subTest(receipt_field=field):
                self.composition["db"].execute(
                    f"UPDATE task_authorizations SET {field}=? WHERE task_id=?", (value, tid)
                )
                with self.assertRaises(PermissionError):
                    self.validate(tid)
                self.composition["db"].execute(
                    f"UPDATE task_authorizations SET {field}=? WHERE task_id=?", (receipt[field], tid)
                )
        for field in ("params", "config_snapshot"):
            changed = copy.deepcopy(record[field])
            if field == "params":
                changed["normalized"]["content"] = "unauthorized altered input"
            else:
                changed["processing"]["mode"] = "model"
            self.composition["db"].execute(f"UPDATE tasks SET {field}=? WHERE id=?", (json.dumps(changed), tid))
            with self.assertRaises(PermissionError):
                self.validate(tid)
            self.composition["db"].execute(f"UPDATE tasks SET {field}=? WHERE id=?", (json.dumps(record[field]), tid))
        source = self.store.episodes[receipt["source_id"]]
        self.store.add_episode(replace(source, content=source.content + "\nAltered fixture source"))
        with self.assertRaises(PermissionError):
            self.validate(tid)
        self.assertEqual(self.request("/v1/tasks/" + tid)[0], 404)
        self.assertEqual(self.composition["journal"].load_task(tid)["status"], "pending")

    def test_logout_job_continues_cancel_password_revokes_and_bad_head_does_not_starve(self):
        browser = self.browser()
        account = self.register(browser)
        continued = self.task(browser, "continue-after-logout")
        canceled = self.task(browser, "cancel-after-logout")
        self.assertEqual(browser.request("/v1/tasks/" + canceled + "/cancel", {})[0], 200)
        self.assertEqual(self.composition["journal"].load_task(canceled)["status"], "canceled")
        self.assertEqual(self.receipt(canceled)["status"], "revoked")
        self.assertEqual(browser.request("/v1/auth/logout", {})[0], 200)
        self.validate(continued)
        self.composition["worker"]._process_task(continued)
        self.assertEqual(self.composition["journal"].load_task(continued)["status"], "succeeded")
        self.assertTrue(
            any(e.anchor_episode == self.receipt(continued)["source_id"] for e in self.store.entries.values())
        )
        self.assertIn(self.receipt(canceled)["source_id"], self.store.episodes)
        self.login(browser, account["user"]["username"])
        bad = self.task(browser, "bad-head")
        good = self.task(browser, "good-next")
        self.composition["db"].execute("UPDATE task_authorizations SET status='revoked' WHERE task_id=?", (bad,))
        worker = self.composition["worker"]
        worker._process_task(bad)
        self.assertEqual(self.composition["journal"].load_task(bad)["status"], "failed")
        worker._process_task(good)
        self.assertEqual(self.composition["journal"].load_task(good)["status"], "succeeded")
        old = self.task(browser, "password-bound-job")
        status, key, _ = browser.request("/v1/keys", {"role": "agent", "note": "password-toggle"})
        self.assertEqual(status, 200, key)
        status, changed, _ = browser.request(
            "/v1/auth/password",
            {
                "current_password": self.PASSWORD,
                "new_password": self.NEW_PASSWORD,
                "revoke_agents": False,
            },
        )
        self.assertEqual(status, 200, changed)
        self.assertTrue(changed["requires_login"])
        self.assertEqual(browser.request("/v1/auth/session")[0], 401)
        with self.assertRaises(PermissionError):
            self.validate(old)
        worker._process_task(old)
        self.assertEqual(self.composition["journal"].load_task(old)["status"], "failed")
        self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + key["key"]})[0], 200)
        self.login(browser, account["user"]["username"], self.NEW_PASSWORD)
        status, changed, _ = browser.request(
            "/v1/auth/password",
            {
                "current_password": self.NEW_PASSWORD,
                "new_password": self.PASSWORD,
                "revoke_agents": True,
            },
        )
        self.assertEqual(status, 200, changed)
        self.assertGreaterEqual(changed["agents_revoked"], 1)
        self.assertEqual(self.request("/v1/identity", headers={"Authorization": "Bearer " + key["key"]})[0], 401)

    def test_finite_job_does_not_touch_old_entities_and_write_fence_rechecks_revocation(self):
        from metamemory.domain.models import Segment

        browser = self.browser()
        account = self.register(browser)
        identity = account["identity"]
        from metamemory_framework.security.context import make_tenant, set_tenant

        set_tenant(make_tenant(identity["tenant_id"], identity["domain_id"], identity["owner_actor"]))  # RLS：夹具直写持租户上下文
        old = self.store.create_entity(account["identity"]["tenant_id"], "OpenAI")
        self.store.link_alias(old, "OpenAI")
        before = old.mention_count
        tid = self.task(browser, "single-source-entities", "OpenAI source-bound processing fixture。")
        self.composition["worker"]._process_task(tid)
        record = self.composition["journal"].load_task(tid)
        self.assertEqual(record["status"], "succeeded")
        self.assertEqual(self.store.entities[old.entity_id].mention_count, before)
        self.assertEqual(record["steps"]["entities"]["output"]["reason"], "task_source_scope")
        self.assertEqual(self.store.db.query("SELECT 1 FROM association_edges WHERE dst_id=?", (old.entity_id,)), [])
        pending = self.task(browser, "transaction-recheck", "Finite write guard fixture。")
        record = self.composition["journal"].load_task(pending)
        context, _ = self.composition["worker"].context_factory(record)
        self.assertTrue(self.composition["journal"].claim_task(pending, "explicit-test-lease"))
        source = self.receipt(pending)["source_id"]

        def authorize():
            return context.session["task_authorization"](record, locked=True)

        with self.store.db.fenced(pending, "explicit-test-lease", authorize):
            self.store.add_segment(Segment("seg-allowed-write", source, "Finite", (0, 6), "fixture", "v1"))
            self.assertIn("seg-allowed-write", self.store.segments)
            # Separate commit under the same fence; no successful authorization may be cached across it.
            self.store.db.execute("UPDATE task_authorizations SET status='revoked' WHERE task_id=?", (pending,))
            with self.assertRaises(PermissionError):
                self.store.add_segment(Segment("seg-denied-write", source, "Finite", (0, 6), "fixture", "v1"))
        self.assertNotIn("seg-denied-write", self.store.segments)
        self.composition["journal"].release_lease(pending, "explicit-test-lease", "failed")


class TestAccounts(AccountScenarios, HttpIntegrationCase):
    pass
