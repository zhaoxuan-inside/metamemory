"""Real owner-private followup state; fixture profiles are synthetic, no commercial demand implied."""

import hashlib
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from common import HttpIntegrationCase
from test_accounts import BrowserClient
from test_opportunities import OpportunityScenarios


class FollowupScenarios:
    # Reuse only production-facing helper methods, never inherit another scenario's test_* methods.
    protocol = OpportunityScenarios.protocol
    profile = OpportunityScenarios.profile
    settings = OpportunityScenarios.settings
    body = OpportunityScenarios.body
    enable = OpportunityScenarios.enable
    discover = OpportunityScenarios.discover
    ids = OpportunityScenarios.ids
    detail = OpportunityScenarios.detail

    def setUp(self):
        super().setUp()
        keys = self.composition["keys"]
        self.b_key = keys.create("t2", "d2", "bob")
        self.b = {"Authorization": "Bearer " + self.b_key}
        self.b_second = {"Authorization": "Bearer " + keys.create("t2", "d2", "bob")}
        self.b_agent = {
            "Authorization": "Bearer " + keys.create("t2", "d2", "bob-agent", role="agent", owner_actor="bob")
        }
        self.b_reader = {"Authorization": "Bearer " + keys.create("t2", "d2", "bob", role="reader")}
        self.foreign = {"Authorization": "Bearer " + keys.create("t2", "d2", "eve")}

    def follow(self, mid, state="saved", revision=0, headers=None):
        return self.request(
            "/v1/opportunities/followups",
            {
                "profile_id": mid,
                "state": state,
                "expected_revision": revision,
            },
            self.b if headers is None else headers,
        )

    def followed(self, mid, state="saved", revision=0, headers=None):
        status, out = self.follow(mid, state, revision, headers)
        self.assertEqual(status, 200, out)
        return out

    def record(self, mid, headers=None):
        status, out = self.request("/v1/opportunities/followups/" + mid, headers=self.b if headers is None else headers)
        self.assertEqual(status, 200, out)
        return out

    def records(self, state="saved", after="", limit=10, headers=None):
        status, out = self.request(
            f"/v1/opportunities/followups?state={state}&after={after}&limit={limit}",
            headers=self.b if headers is None else headers,
        )
        self.assertEqual(status, 200, out)
        return out

    def offer(self, content="python design followup fixture"):
        profile = self.profile(content)
        self.enable(profile)
        return profile

    def test_owner_state_is_default_empty_cross_key_shared_and_not_foreign(self):
        profile = self.offer()
        mid = profile["memory_id"]
        empty = self.record(mid)
        self.assertEqual((empty["state"], empty["revision"]), ("cleared", 0))
        self.assertEqual(self.records()["items"], [])
        saved = self.followed(mid)
        self.assertTrue(saved["available"])
        self.assertEqual(saved["item"]["profile_id"], mid)
        self.assertEqual(self.record(mid, self.b_second), saved)
        foreign = self.record(mid, self.foreign)
        self.assertEqual((foreign["state"], foreign["revision"]), ("cleared", 0))
        self.assertEqual(self.records(headers=self.foreign)["items"], [])
        self.followed(mid, "dismissed", saved["revision"], self.b_second)
        self.assertEqual(self.record(mid)["state"], "dismissed")
        self.assertEqual(self.record(mid, self.foreign)["state"], "cleared")

    def test_cas_tombstone_delayed_save_and_two_real_requests_cannot_overwrite(self):
        profile = self.offer()
        mid = profile["memory_id"]
        cleared = self.followed(mid, "cleared")
        self.assertEqual(cleared["revision"], 1)
        self.assertEqual(self.follow(mid, "saved", 0)[0], 409)
        saved = self.followed(mid, "saved", 1)
        self.assertEqual(self.follow(mid, "dismissed", 1)[0], 409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(self.follow, mid, state, saved["revision"], headers)
                for state, headers in (("cleared", self.b), ("dismissed", self.b_second))
            ]
            results = [future.result() for future in futures]
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        self.assertEqual(self.record(mid)["revision"], saved["revision"] + 1)
        nonexistent = "mem_" + uuid.uuid4().hex
        tombstone = self.followed(nonexistent, "cleared")
        self.assertFalse(tombstone["available"])
        self.assertIsNone(tombstone["item"])
        self.assertEqual(self.follow(nonexistent, "saved", 1)[0], 404)

    def test_agents_readers_and_tasks_cannot_read_or_write_private_preferences(self):
        profile = self.offer()
        mid = profile["memory_id"]
        self.followed(mid)
        for headers in (self.b_agent, self.b_reader):
            self.assertEqual(self.request("/v1/opportunities/followups?state=saved", headers=headers)[0], 403)
            self.assertEqual(self.request("/v1/opportunities/followups/" + mid, headers=headers)[0], 403)
            self.assertEqual(self.follow(mid, "cleared", 1, headers)[0], 403)
        task_key = self.composition["keys"].create("t2", "d2", "bob", owner_actor="bob", credential_kind="task")
        headers = {"Authorization": "Bearer " + task_key}
        self.assertIn(self.request("/v1/opportunities/followups?state=saved", headers=headers)[0], (401, 403))
        self.assertIn(self.follow(mid, "cleared", 1, headers)[0], (401, 403))
        status, out = self.request(
            "/v1/opportunities/followups",
            {
                "profile_id": mid,
                "state": "cleared",
                "expected_revision": 1,
                "owner_actor": "bob",
                "tenant_id": "t2",
                "actor": "bob",
            },
            self.foreign,
        )
        self.assertEqual(status, 400, out)
        self.assertEqual(self.record(mid)["state"], "saved")

    def test_dismissed_filters_human_before_limit_but_agent_results_are_unchanged(self):
        high = self.offer("python design expert")
        low = self.offer("python general")
        before = self.discover(query="python design", headers=self.b_agent, limit=1)
        self.assertEqual(before["items"][0]["profile_id"], high["memory_id"])
        dismissed = self.followed(high["memory_id"], "dismissed")
        human = self.discover(query="python design", limit=1)
        self.assertEqual([i["profile_id"] for i in human["items"]], [low["memory_id"]])
        self.assertFalse(human["partial"])
        self.assertEqual(self.discover(query="python design", headers=self.b_agent, limit=1), before)
        self.followed(high["memory_id"], "cleared", dismissed["revision"])
        self.assertEqual(self.discover(query="python design", limit=1)["items"][0]["profile_id"], high["memory_id"])

    def test_withdrawal_deletion_unavailable_placeholders_and_clear_do_not_replay_snapshot(self):
        profile = self.offer("python private-followup-withdraw-sentinel")
        mid = profile["memory_id"]
        saved = self.followed(mid)
        self.protocol(
            "layer_profile_set",
            {"memory_id": mid, "enabled": False, "audience": "public", "expected_revision": profile["revision"]},
        )
        unavailable = self.record(mid)
        self.assertFalse(unavailable["available"])
        self.assertIsNone(unavailable["item"])
        self.assertNotIn(profile["content"], json.dumps(unavailable))
        self.assertNotIn("mm://", json.dumps(unavailable))
        self.assertEqual(self.detail(profile)[0], 404)
        self.assertEqual(self.follow(mid, "dismissed", saved["revision"])[0], 404)
        self.followed(mid, "cleared", saved["revision"])
        removed = self.offer("python deleted-followup-sentinel")
        previous = self.followed(removed["memory_id"])
        status, out = self.request("/v1/manage/forget", {"memory_id": removed["memory_id"], "mode": "hard"})
        self.assertEqual(status, 200, out)
        current = self.record(removed["memory_id"])
        self.assertFalse(current["available"])
        self.assertIsNone(current["item"])
        cleared = self.followed(removed["memory_id"], "cleared", previous["revision"])
        self.assertGreater(cleared["revision"], previous["revision"])
        self.assertEqual(self.record(removed["memory_id"])["state"], "cleared")
        expired = self.offer("python expired-followup-sentinel")
        self.followed(expired["memory_id"])
        self.store.db.execute(
            "UPDATE opportunity_listings SET expires_at=? WHERE profile_id=?", (time.time() - 1, expired["memory_id"])
        )
        self.assertIsNone(self.record(expired["memory_id"])["item"])
        source = self.seed_entry()
        derived = self.profile("python source-followup-sentinel", sources=[source.entry_id])
        self.enable(derived)
        self.followed(derived["memory_id"])
        status, corrected = self.request(
            "/v1/manage/correct",
            {
                "memory_id": source.entry_id,
                "correction": "MetaMemory changed source for saved reference",
            },
        )
        self.assertEqual(status, 200, corrected)
        self.assertFalse(self.record(derived["memory_id"])["available"])
        self.assertIsNone(self.record(derived["memory_id"])["item"])

    def test_stable_reference_reappears_only_with_current_permission_and_pagination_survives_unavailable(self):
        profiles = [self.offer("python stable-followup-" + str(i)) for i in range(3)]
        for profile in profiles:
            self.followed(profile["memory_id"])
        ordered = sorted(profiles, key=lambda p: p["memory_id"])
        first = ordered[0]
        off = self.protocol(
            "layer_profile_set",
            {
                "memory_id": first["memory_id"],
                "enabled": False,
                "audience": "public",
                "expected_revision": first["revision"],
            },
        )
        page = self.records(limit=1)
        self.assertEqual(page["items"][0]["profile_id"], first["memory_id"])
        self.assertFalse(page["items"][0]["available"])
        self.assertTrue(page["next_cursor"])
        next_page = self.records(after=page["next_cursor"], limit=1)
        self.assertEqual(next_page["items"][0]["profile_id"], ordered[1]["memory_id"])
        active = self.protocol(
            "layer_profile_set",
            {
                "memory_id": first["memory_id"],
                "enabled": True,
                "audience": "public",
                "expected_revision": off["revision"],
            },
        )
        self.assertFalse(self.record(first["memory_id"])["available"])
        self.enable(active, settings=self.settings(active))
        restored = self.record(first["memory_id"])
        self.assertTrue(restored["available"])
        self.assertEqual(restored["state"], "saved")
        self.assertEqual(restored["item"]["profile_revision"], active["revision"])

    def test_true_quota_boundaries_allow_clear_and_existing_row_updates(self):
        from metamemory_framework.security.context import make_tenant, set_tenant

        set_tenant(make_tenant("t2", "d2", "bob"))  # RLS：夹具直写须持租户上下文
        profile = self.offer()
        mid = profile["memory_id"]
        initial = self.followed(mid)
        now = time.time()
        refs = ["mem_" + uuid.uuid4().hex for _ in range(1999)]
        with self.store.db.transaction():
            for i, ref in enumerate(refs):
                self.store.db.execute(
                    "INSERT INTO opportunity_followups VALUES(?,?,?,?,?,?,?)",
                    ("t2", "d2", "bob", ref, "saved" if i < 199 else "cleared", 1, now),
                )
        self.assertEqual(
            self.store.db.query("SELECT COUNT(*) AS n FROM opportunity_followups WHERE owner_actor='bob'")[0]["n"], 2000
        )
        self.assertEqual(self.follow("mem_" + uuid.uuid4().hex, "cleared")[0], 429)
        switched = self.followed(mid, "dismissed", initial["revision"])
        cleared = self.followed(mid, "cleared", switched["revision"])
        self.followed(mid, "saved", cleared["revision"])
        self.assertEqual(
            self.store.db.query("SELECT COUNT(*) AS n FROM opportunity_followups WHERE owner_actor='bob'")[0]["n"], 2000
        )
        other_profile = self.offer("python quota candidate")
        # A real existing cleared reference can be restored only after the active count has room.
        slot = refs[-1]
        self.store.db.execute(
            "UPDATE opportunity_followups SET profile_id=? WHERE tenant_id=? AND domain_id=? "
            "AND owner_actor=? AND profile_id=?",
            (other_profile["memory_id"], "t2", "d2", "bob", slot),
        )
        self.assertEqual(self.follow(other_profile["memory_id"], "saved", 1)[0], 429)
        self.followed(mid, "cleared", self.record(mid)["revision"])
        self.followed(other_profile["memory_id"], "saved", 1)

    def test_ephemeral_query_no_snapshots_no_automatic_contact_and_invalid_shapes(self):
        profile = self.offer("python followup-content-snapshot-sentinel")
        before = {
            table: self.store.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
            for table in ("tasks", "social_relationships", "memory_entries", "memory_episodes")
        }
        marker = "followup-query-sentinel-" + uuid.uuid4().hex
        self.discover(query=marker + " python")
        saved = self.followed(profile["memory_id"])
        self.followed(profile["memory_id"], "dismissed", saved["revision"])
        for table, count in before.items():
            self.assertEqual(self.store.db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"], count)
        from metamemory_framework.security.context import make_tenant, set_tenant

        set_tenant(make_tenant("t2", "d2", "bob"))  # RLS：夹具直读须持租户上下文
        row = dict(
            self.store.db.query("SELECT * FROM opportunity_followups WHERE profile_id=?", (profile["memory_id"],))[0]
        )
        self.assertEqual(
            set(row), {"tenant_id", "domain_id", "owner_actor", "profile_id", "state", "revision", "updated_at"}
        )
        self.assertNotIn(profile["content"], repr(row))
        self.assertNotIn("mm://", repr(row))
        if self.composition["config"]["storage"]["backend"] == "postgres":
            tables = [
                r["table_name"]
                for r in self.store.db.query(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
                )
            ]
        else:
            tables = [r["name"] for r in self.store.db.query("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            self.assertRegex(table, r"^[A-Za-z_][A-Za-z0-9_]*$")
            self.assertNotIn(marker, repr([dict(r) for r in self.store.db.query(f'SELECT * FROM "{table}"')]), table)
        for body in (
            [marker],
            {"profile_id": profile["memory_id"], "state": "saved", "expected_revision": True},
            {"profile_id": "invalid", "state": "cleared", "expected_revision": 0},
            {"profile_id": profile["memory_id"], "state": "unexpected", "expected_revision": 2},
        ):
            status, out = self.request("/v1/opportunities/followups", body, self.b)
            self.assertEqual(status, 400, out)
            self.assertNotIn(marker, json.dumps(out))

    def test_browser_csrf_logout_and_current_key_revocation_are_enforced(self):
        browser = BrowserClient(self.base)
        browser.challenge()
        status, account, _ = browser.request(
            "/v1/auth/register",
            {
                "username": "followup-" + uuid.uuid4().hex[:12],
                "password": "Followup fixture password 79!",
            },
        )
        self.assertEqual(status, 200, account)
        browser.csrf = account["csrf_token"]
        profile = self.offer()
        body = {"profile_id": profile["memory_id"], "state": "saved", "expected_revision": 0}
        self.assertEqual(browser.request("/v1/opportunities/followups", body, csrf=False)[0], 403)
        status, out, _ = browser.request("/v1/opportunities/followups", body)
        self.assertEqual(status, 200, out)
        self.assertEqual(browser.request("/v1/auth/logout", {})[0], 200)
        self.assertEqual(browser.request("/v1/opportunities/followups?state=saved")[0], 401)
        self.composition["keys"].revoke(hashlib.sha256(self.b_key.encode()).hexdigest(), "t2", "d2", owner_actor="bob")
        self.assertEqual(self.request("/v1/opportunities/followups?state=saved", headers=self.b)[0], 401)


class TestFollowups(FollowupScenarios, HttpIntegrationCase):
    pass
