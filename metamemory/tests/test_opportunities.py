"""Real HTTP/database acceptance of explicit profile-only opportunity discovery.

All identities, published offers and queries are synthetic fixtures, not real commercial demand.
"""

import json
import time
import uuid
from urllib.parse import quote

from common import HttpIntegrationCase
from test_accounts import BrowserClient


class OpportunityScenarios:
    def setUp(self):
        super().setUp()
        keys = self.composition["keys"]
        self.b = {"Authorization": "Bearer " + keys.create("t2", "d2", "bob")}
        self.b_agent_key = keys.create("t2", "d2", "bob-agent", role="agent", owner_actor="bob")
        self.b_agent = {"Authorization": "Bearer " + self.b_agent_key}
        self.own_agent = {
            "Authorization": "Bearer " + keys.create("t1", "d1", "alice-agent", role="agent", owner_actor="alice")
        }
        self.stranger = {"Authorization": "Bearer " + keys.create("t3", "d3", "charlie")}

    def protocol(self, action, body):
        status, out = self.request("/v1/protocol", {"action": action, "body": body})
        self.assertEqual(status, 200, out)
        return out

    def profile(self, content="MetaMemory python design", audience="public", sources=None, publish=True):
        draft = self.protocol("layer_profile_create", {"content": content, "source_ids": sources or []})
        if not publish:
            return draft
        return self.protocol(
            "layer_profile_set",
            {
                "memory_id": draft["memory_id"],
                "enabled": True,
                "audience": audience,
                "expected_revision": draft["revision"],
            },
        )

    def settings(self, profile, headers=None):
        status, out = self.request(
            "/v1/opportunities/settings?profile_id=" + quote(profile["memory_id"]), headers=headers
        )
        self.assertEqual(status, 200, out)
        return out

    def body(self, profile, kind="offer", days=7, settings=None):
        current = settings if settings is not None else self.settings(profile)
        return {
            "profile_id": profile["memory_id"],
            "enabled": True,
            "expected_revision": current["revision"],
            "profile_revision": profile["revision"],
            "kind": kind,
            "days": days,
            "confirm": True,
        }

    def enable(self, profile, **kwargs):
        status, out = self.request("/v1/opportunities/settings", self.body(profile, **kwargs))
        self.assertEqual(status, 200, out)
        self.assertTrue(out["enabled"])
        self.assertTrue(out["effective"])
        return out

    def discover(self, kind="need", query="python", headers=None, limit=10):
        status, out = self.request(
            "/v1/opportunities/discover",
            {
                "query": query,
                "kind": kind,
                "limit": limit,
            },
            self.b if headers is None else headers,
        )
        self.assertEqual(status, 200, out)
        self.assertEqual(out["rule_version"], "profile-terms-v1")
        return out

    def ids(self, **kwargs):
        return {item["profile_id"] for item in self.discover(**kwargs)["items"]}

    def detail(self, profile, headers=None):
        return self.request("/v1/opportunities/" + profile["memory_id"], headers=self.b if headers is None else headers)

    def test_public_profile_is_not_opportunity_consent_and_preview_is_owner_only(self):
        profile = self.profile()
        state = self.settings(profile)
        self.assertEqual(state["revision"], 0)
        self.assertFalse(state["enabled"])
        self.assertFalse(state["effective"])
        self.assertEqual(state["preview"]["content"], profile["content"])
        self.assertEqual(state["preview"]["contact_address"], "mm://t1/d1/alice")
        self.assertEqual(self.ids(), set())
        self.assertEqual(self.detail(profile)[0], 404)
        status, ordinary = self.request("/v1/search", {"query": "python", "scope": "public"}, self.b)
        self.assertEqual(status, 200, ordinary)
        self.assertIn(profile["memory_id"], {item["memory_id"] for item in ordinary["items"]})
        self.assertNotIn("contact_address", json.dumps(ordinary))
        self.assertEqual(
            self.request("/v1/opportunities/settings?profile_id=" + profile["memory_id"], headers=self.b)[0], 404
        )
        self.assertEqual(self.request("/v1/opportunities/settings?profile_id=nonexistent", headers=self.b)[0], 404)

    def test_complementary_direction_real_terms_projection_and_self_exclusion(self):
        offer = self.profile("MetaMemory Python DESIGN")
        need = self.profile("MetaMemory python design demand")
        self.enable(offer, kind="offer")
        self.enable(need, kind="need")
        result = self.discover(kind="need", query="PYTHON design", headers=self.b_agent)
        self.assertEqual({item["profile_id"] for item in result["items"]}, {offer["memory_id"]})
        item = result["items"][0]
        self.assertEqual({term.casefold() for term in item["matching_terms"]}, {"python", "design"})
        self.assertEqual(item["contact_address"], "mm://t1/d1/alice")
        self.assertEqual(item["confidence_label"], "unverified")
        self.assertIn("合作待双方确认", item["basis"])
        self.assertNotIn("source_ids", item)
        self.assertNotIn("anchor", item)
        self.assertNotIn("owner_actor", item)
        self.assertEqual(self.ids(kind="offer", query="python"), {need["memory_id"]})
        self.assertEqual(self.ids(kind="need", query="unmatched-transient-fixture"), set())
        self.assertEqual(self.ids(headers={"Authorization": "Bearer " + self.api_key}), set())
        self.assertEqual(self.ids(headers=self.own_agent), set())
        status, detail = self.detail(offer, self.b_agent)
        self.assertEqual(status, 200, detail)
        self.assertEqual(detail["matching_terms"], [])

    def test_confirm_ttl_bounds_cas_close_and_delayed_enable(self):
        profile = self.profile()
        body = self.body(profile)
        for change in ({"confirm": False}, {"confirm": "true"}, {"days": 2}, {"days": 0}, {"kind": "cooperate"}):
            status, out = self.request("/v1/opportunities/settings", {**body, **change})
            self.assertEqual(status, 400, out)
        self.assertEqual(self.settings(profile)["revision"], 0)
        enabled = self.enable(profile, days=1)
        self.assertGreater(enabled["expires_at"], time.time() + 86390)
        self.assertLessEqual(enabled["expires_at"], time.time() + 86410)
        status, closed = self.request(
            "/v1/opportunities/settings",
            {
                "profile_id": profile["memory_id"],
                "enabled": False,
                "expected_revision": enabled["revision"],
            },
        )
        self.assertEqual(status, 200, closed)
        self.assertFalse(closed["effective"])
        self.assertGreater(closed["revision"], enabled["revision"])
        self.assertEqual(self.request("/v1/opportunities/settings", body)[0], 409)
        self.assertEqual(self.detail(profile)[0], 404)
        self.assertFalse(self.settings(profile)["enabled"])
        untouched = self.profile("python never-enabled profile")
        delayed_enable = self.body(untouched)
        status, tombstone = self.request(
            "/v1/opportunities/settings",
            {
                "profile_id": untouched["memory_id"],
                "enabled": False,
                "expected_revision": 0,
            },
        )
        self.assertEqual(status, 200, tombstone)
        self.assertEqual(tombstone["revision"], 1)
        self.assertFalse(tombstone["enabled"])
        self.assertIsNone(tombstone["kind"])
        self.assertEqual(self.request("/v1/opportunities/settings", delayed_enable)[0], 409)
        self.assertEqual(self.detail(untouched)[0], 404)
        events = self.composition["audit"].tail(tenant_id="t1", domain_id="d1", action_prefix="opportunity.")
        self.assertEqual(len(events), 3, "Only successful consent changes enter the same-transaction audit")
        self.assertEqual(
            [e["action"] for e in reversed(events)],
            ["opportunity.enable", "opportunity.disable", "opportunity.disable"],
        )
        self.assertTrue(self.composition["audit"].verify()["ok"])
        self.assertTrue(all(e["who"] == "alice" for e in events))

    def test_profile_version_change_expiry_and_source_change_close_old_detail(self):
        source = self.seed_entry()
        profile = self.profile(sources=[source.entry_id])
        enabled = self.enable(profile)
        self.assertEqual(self.detail(profile)[0], 200)
        self.store.db.execute(
            "UPDATE opportunity_listings SET expires_at=? WHERE profile_id=?", (time.time() - 1, profile["memory_id"])
        )
        self.assertEqual(self.detail(profile)[0], 404)
        self.assertNotIn(profile["memory_id"], self.ids())
        self.store.db.execute(
            "UPDATE opportunity_listings SET expires_at=? WHERE profile_id=?",
            (enabled["expires_at"], profile["memory_id"]),
        )
        updated = self.protocol(
            "layer_profile_set",
            {
                "memory_id": profile["memory_id"],
                "enabled": True,
                "audience": "public",
                "expected_revision": profile["revision"],
            },
        )
        self.assertEqual(self.detail(profile)[0], 404)
        self.assertFalse(self.settings(updated)["effective"])
        self.enable(updated, settings=self.settings(updated))
        status, correction = self.request(
            "/v1/manage/correct",
            {
                "memory_id": source.entry_id,
                "correction": "MetaMemory source revision changed",
            },
        )
        self.assertEqual(status, 200, correction)
        self.assertEqual(self.detail(profile)[0], 404)
        self.assertNotIn(profile["memory_id"], self.ids())
        # Owner can close an ineffective or stale listing without first reviving its source.
        state = self.settings(updated)
        status, closed = self.request(
            "/v1/opportunities/settings",
            {
                "profile_id": profile["memory_id"],
                "enabled": False,
                "expected_revision": state["revision"],
            },
        )
        self.assertEqual(status, 200, closed)
        self.assertFalse(closed["enabled"])
        withdrawn = self.profile("python withdrawn-profile fixture")
        self.enable(withdrawn)
        self.assertEqual(self.detail(withdrawn)[0], 200)
        self.protocol(
            "layer_profile_set",
            {
                "memory_id": withdrawn["memory_id"],
                "enabled": False,
                "audience": "public",
                "expected_revision": withdrawn["revision"],
            },
        )
        self.assertEqual(self.detail(withdrawn)[0], 404)
        source2 = self.seed_entry()
        removed_source_profile = self.profile("python deleted-source fixture", sources=[source2.entry_id])
        self.enable(removed_source_profile)
        self.assertEqual(self.detail(removed_source_profile)[0], 200)
        status, forgotten = self.request("/v1/manage/forget", {"memory_id": source2.entry_id, "mode": "hard"})
        self.assertEqual(status, 200, forgotten)
        self.assertEqual(self.detail(removed_source_profile)[0], 404)
        self.assertNotIn(removed_source_profile["memory_id"], self.ids())

    def test_contacts_audience_and_current_relationship_control_match_and_address(self):
        profile = self.profile(audience="contacts")
        self.enable(profile)
        self.assertEqual(self.ids(), set())
        self.assertEqual(self.detail(profile)[0], 404)
        status, relationship = self.request(
            "/v1/relationships",
            {
                "target": {"tenant_id": "t2", "domain_id": "d2", "actor": "bob"},
            },
        )
        self.assertEqual(status, 200, relationship)
        path = "/v1/relationships/" + relationship["relationship_id"] + "/respond"
        self.assertEqual(self.request(path, {"decision": "accept"}, self.b)[0], 200)
        self.assertIn(profile["memory_id"], self.ids(headers=self.b_agent))
        self.assertEqual(self.detail(profile, self.b_agent)[0], 200)
        self.assertNotIn(profile["memory_id"], self.ids(headers=self.stranger))
        self.assertEqual(self.request(path, {"decision": "revoke"}, self.b)[0], 200)
        self.assertEqual(self.detail(profile, self.b_agent)[0], 404)
        self.assertNotIn(profile["memory_id"], self.ids(headers=self.b_agent))

    def test_agent_is_read_only_and_private_or_draft_memory_cannot_be_enabled(self):
        profile = self.profile()
        draft = self.profile(publish=False)
        for headers in (self.own_agent, self.b_agent, self.b):
            status, out = self.request("/v1/opportunities/settings", self.body(profile), headers)
            self.assertIn(status, (403, 404), out)
        self.assertEqual(self.settings(profile)["revision"], 0)
        status, out = self.request("/v1/opportunities/settings", self.body(draft))
        self.assertIn(status, (400, 409), out)
        private = self.seed_entry()
        status, out = self.request(
            "/v1/opportunities/settings",
            {
                "profile_id": private.entry_id,
                "enabled": True,
                "expected_revision": 0,
                "profile_revision": private.policy_revision,
                "kind": "offer",
                "days": 7,
                "confirm": True,
            },
        )
        self.assertIn(status, (400, 404), out)
        self.composition["authz"].grant(
            "t2:bob-agent", private.entry_id, "L5", "opportunity-mining", tenant_id="t1", domain_id="d1"
        )
        self.assertEqual(self.ids(query="MetaMemory", headers=self.b_agent), set())
        self.enable(profile)
        self.assertIn(profile["memory_id"], self.ids(headers=self.b_agent))
        self.composition["keys"].revoke(
            __import__("hashlib").sha256(self.b_agent_key.encode()).hexdigest(),
            "t2",
            "d2",
            owner_actor="bob",
        )
        self.assertEqual(
            self.request("/v1/opportunities/discover", {"query": "python", "kind": "need"}, self.b_agent)[0], 401
        )

    def test_query_is_ephemeral_and_discovery_creates_no_relationship_or_job(self):
        profile = self.profile()
        self.enable(profile)
        marker = "querysecret" + uuid.uuid4().hex
        before = {
            table: self.store.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
            for table in ("memory_entries", "memory_episodes", "tasks", "social_relationships")
        }
        result = self.discover(query=marker + " python")
        self.assertNotIn(marker, json.dumps(result), "Discovery must not echo the temporary query")
        status, error = self.request(
            "/v1/opportunities/discover",
            {
                "query": marker + "x" * 260,
                "kind": "need",
            },
            self.b,
        )
        self.assertEqual(status, 400, error)
        self.assertNotIn(marker, json.dumps(error), "Validation errors must not echo private query input")
        self.assertIn(profile["memory_id"], {item["profile_id"] for item in result["items"]})
        for table, count in before.items():
            self.assertEqual(self.store.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"], count, table)
        if self.composition["config"]["storage"]["backend"] == "postgres":
            tables = [
                r["table_name"]
                for r in self.store.db.query(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_type='BASE TABLE'"
                )
            ]
        else:
            tables = [r["name"] for r in self.store.db.query("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            self.assertRegex(table, r"^[A-Za-z_][A-Za-z0-9_]*$")
            for row in self.store.db.query(f'SELECT * FROM "{table}"'):
                self.assertNotIn(marker, repr(dict(row)), "Temporary query leaked into " + table)
        self.assertEqual(self.store.db.query("SELECT COUNT(*) AS n FROM llm_calls")[0]["n"], 0)
        # Framework body validation must not bypass the service's fixed, private errors.
        import urllib.error
        import urllib.request

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for path in ("/v1/opportunities/discover", "/v1/opportunities/settings"):
            for raw in (json.dumps([marker]).encode(), ('{"query":"' + marker + '",').encode()):
                with self.subTest(path=path, malformed=raw[-1:] == b","):
                    request = urllib.request.Request(
                        self.base + path,
                        data=raw,
                        headers={"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        response = opener.open(request, timeout=5)
                    except urllib.error.HTTPError as error:
                        response = error
                    with response:
                        self.assertEqual(response.status, 400)
                        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
                        self.assertNotIn(marker, response.read().decode())

    def test_limit_filters_before_rank_partial_dedupe_and_invalid_input(self):
        for _ in range(4):
            self.profile("python design hidden-no-consent")
        first = self.profile("python design first")
        second = self.profile("python design second")
        self.enable(first)
        self.enable(second)
        out = self.discover(query="python design", limit=1)
        self.assertEqual(len(out["items"]), 1)
        self.assertTrue(out["partial"])
        self.assertEqual(out["items"][0]["profile_id"], min(first["memory_id"], second["memory_id"]))
        full = self.discover(query="python design", limit=20)
        self.assertEqual(len({item["profile_id"] for item in full["items"]}), 2)
        self.assertFalse(full["partial"])
        for body in (
            {"query": "x", "kind": "need"},
            {"query": "  ", "kind": "need"},
            {"query": "python", "kind": "cooperate"},
            {"query": "python", "kind": "need", "limit": 21},
        ):
            status, error = self.request("/v1/opportunities/discover", body, self.b)
            self.assertEqual(status, 400, error)

    def test_browser_owner_requires_csrf_and_account_disable_removes_current_match(self):
        browser = BrowserClient(self.base)
        username = "opp-" + uuid.uuid4().hex[:12]
        browser.challenge()
        status, account, _ = browser.request(
            "/v1/auth/register",
            {
                "username": username,
                "password": "Opportunity fixture password 67!",
            },
        )
        self.assertEqual(status, 200, account)
        browser.csrf = account["csrf_token"]
        status, draft, _ = browser.request(
            "/v1/protocol",
            {
                "action": "layer_profile_create",
                "body": {
                    "content": "python browser-owner profile",
                    "source_ids": [],
                },
            },
        )
        self.assertEqual(status, 200, draft)
        status, profile, _ = browser.request(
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
        self.assertEqual(status, 200, profile)
        mid = profile["memory_id"]
        status, settings, _ = browser.request("/v1/opportunities/settings?profile_id=" + mid)
        self.assertEqual(status, 200, settings)
        self.assertIn(quote(account["identity"]["owner_actor"], safe=""), settings["preview"]["contact_address"])
        body = {
            "profile_id": mid,
            "enabled": True,
            "expected_revision": 0,
            "profile_revision": profile["revision"],
            "kind": "offer",
            "confirm": True,
        }
        self.assertEqual(browser.request("/v1/opportunities/settings", body, csrf=False)[0], 403)
        status, enabled, _ = browser.request("/v1/opportunities/settings", body)
        self.assertEqual(status, 200, enabled)
        self.assertIn(mid, self.ids())
        self.assertEqual(self.request("/v1/opportunities/" + mid, headers=self.b)[0], 200)
        self.store.db.execute(
            "UPDATE accounts SET status='disabled' WHERE tenant_id=?", (account["identity"]["tenant_id"],)
        )
        self.assertNotIn(mid, self.ids())
        self.assertEqual(self.request("/v1/opportunities/" + mid, headers=self.b)[0], 404)
        self.assertEqual(browser.request("/v1/opportunities/settings?profile_id=" + mid)[0], 401)


class TestOpportunities(OpportunityScenarios, HttpIntegrationCase):
    pass
