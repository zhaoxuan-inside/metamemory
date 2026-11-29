"""Synthetic contacts exercise real HTTP, SQLite transactions and production authorization."""

import hashlib
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

from common import skip_on_pg, HttpIntegrationCase


class TestSocial(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        keys = self.composition["keys"]
        self.b = {"Authorization": "Bearer " + keys.create("t2", "d2", "bob", role="admin")}
        self.c = {"Authorization": "Bearer " + keys.create("t3", "d3", "carol", role="admin")}
        self.b_other_domain = {"Authorization": "Bearer " + keys.create("t2", "other", "bob", role="admin")}
        self.agent = {
            "Authorization": "Bearer " + keys.create("t1", "d1", "alice-agent", role="agent", owner_actor="alice")
        }
        self.target = {"tenant_id": "t2", "domain_id": "d2", "actor": "bob"}

    def invite(self):
        status, out = self.request("/v1/relationships", {"target": self.target})
        self.assertEqual(status, 200, out)
        return out["relationship_id"]

    def connected(self):
        rid = self.invite()
        status, out = self.request(f"/v1/relationships/{rid}/respond", {"decision": "accept"}, self.b)
        self.assertEqual((status, out["state"]), (200, "accepted"))
        return rid

    def intent(self, **extra):
        status, out = self.request(
            "/v1/intents",
            {
                "content": "contactshared collaboration project seeking a designer",
                "visibility": "L2",
                **extra,
            },
        )
        self.assertEqual(status, 200, out)
        return out["intent_id"]

    def share(self, rid, mid, **extra):
        return self.request(
            f"/v1/relationships/{rid}/shares",
            {"memory_id": mid, "purposes": ["search", "agent-context"], **extra},
        )

    def search(self, headers, purpose="search", scope="network"):
        status, out = self.request(
            "/v1/search",
            {"query": "contactshared", "purpose": purpose, "scope": scope},
            headers,
        )
        self.assertEqual(status, 200, out)
        return out["items"]

    def context_items(self, headers):
        status, out = self.request("/v1/context", {"query": "contactshared", "scope": "network"}, headers)
        self.assertEqual(status, 200, out)
        return out["items"]

    def action(self, action, body=None, headers=None):
        return self.request("/v1/protocol", {"action": action, "body": body or {}}, headers)

    def success(self, action, body=None, headers=None):
        status, out = self.action(action, body, headers)
        self.assertEqual(status, 200, out)
        return out

    def profile(self, mid):
        return self.success(
            "layer_profile_create",
            {
                "content": "contactshared permitted collaboration profile",
                "source_ids": [mid],
            },
        )

    def present(self, profile, enabled=True, audience="contacts"):
        return self.action(
            "layer_profile_set",
            {
                "memory_id": profile["memory_id"],
                "expected_revision": profile["revision"],
                "enabled": enabled,
                "audience": audience,
            },
        )

    def published(self, mid, audience="contacts"):
        profile = self.profile(mid)
        status, out = self.present(profile, audience=audience)
        self.assertEqual(status, 200, out)
        return out

    def sensitive_grant(self, mid, purpose="search", ttl=60):
        key_id = hashlib.sha256(self.agent["Authorization"].removeprefix("Bearer ").encode()).hexdigest()
        return self.action(
            "layer_sensitive_grant",
            {
                "memory_id": mid,
                "key_id": key_id,
                "purpose": purpose,
                "ttl_seconds": ttl,
            },
        )

    def test_contact_acceptance_is_not_content_permission(self):
        rid, mid = self.invite(), self.intent()
        self.assertEqual(self.share(rid, mid)[0], 400)
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "accept"})[0],
            400,
        )
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "accept"}, self.c)[0],
            404,
        )
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "accept"}, self.b)[0],
            200,
        )
        self.assertEqual(self.search(self.b), [])
        self.assertEqual(self.context_items(self.b), [])
        self.assertEqual(self.request("/v1/relationships", headers=self.c)[1]["items"], [])

    def test_sensitive_purposes_and_profile_context_respect_domain_isolation(self):
        self.connected()
        mid = self.intent()
        self.assertEqual(self.sensitive_grant(mid)[0], 200)
        self.assertTrue(self.search(self.agent))
        self.assertEqual(self.context_items(self.agent), [])
        self.assertEqual(self.search(self.b), [])
        profile = self.published(mid)
        self.assertEqual([i["memory_id"] for i in self.search(self.b)], [profile["memory_id"]])
        self.assertEqual([i["memory_id"] for i in self.context_items(self.b)], [profile["memory_id"]])
        self.assertEqual(self.search(self.c), [])
        self.assertEqual(self.search(self.b, "opportunity-mining"), [])
        self.assertEqual(self.search(self.b_other_domain), [])
        self.assertEqual(self.context_items(self.b_other_domain), [])
        for body in (
            {"purpose": "search"},
            {"scope": "invalid"},
            {"token_budget": "bad"},
        ):
            with self.subTest(body=body):
                self.assertEqual(
                    self.request("/v1/context", {"query": "contactshared", **body}, self.b)[0],
                    400,
                )

    def test_relationship_revoke_blocks_contacts_but_preserves_independent_public_profile(
        self,
    ):
        rid, mid = self.connected(), self.intent(memory_layer="factual")
        self.published(mid)
        public = self.published(mid, audience="public")
        # Seed an actual legacy authorization record; the new API no longer issues these.
        independent = self.composition["authz"].grant(
            "t2:bob",
            mid,
            "L2",
            "independent",
            ["independent"],
            tenant_id="t1",
            domain_id="d1",
        )
        self.assertEqual(self.search(self.b, "independent"), [])
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "revoke"}, self.b)[0],
            200,
        )
        self.assertEqual([i["memory_id"] for i in self.search(self.b)], [public["memory_id"]])
        self.assertEqual([i["memory_id"] for i in self.context_items(self.b)], [public["memory_id"]])
        # Existing generic grants are retained, but cannot override the new raw-layer ceiling.
        self.assertEqual(self.store.authz[independent.auth_id].status, "active")
        self.assertEqual(self.search(self.b, "independent"), [])
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "revoke"})[0],
            200,
        )
        self.assertEqual(self.share(rid, mid)[0], 400)
        self.assertEqual(self.invite(), rid)
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "accept"}, self.b)[0],
            400,
        )

    def test_profile_disable_persists_and_stale_duplicate_commands_are_rejected(self):
        rid, mid = self.connected(), self.intent()
        draft = self.profile(mid)
        status, first = self.present(draft)
        self.assertEqual(status, 200, first)
        self.assertEqual(self.present(draft)[0], 409)
        status, disabled = self.present(first, enabled=False)
        self.assertEqual(status, 200, disabled)
        self.assertEqual(self.search(self.b), [])
        self.assertEqual(self.context_items(self.b), [])
        with sqlite3.connect(self.composition["db"].db_path) as reopened:
            self.assertEqual(
                reopened.execute(
                    "SELECT state FROM social_relationships WHERE relationship_id=?",
                    (rid,),
                ).fetchone()[0],
                "accepted",
            )
            self.assertEqual(
                reopened.execute(
                    "SELECT profile_state FROM memory_access WHERE entry_id=?",
                    (draft["memory_id"],),
                ).fetchone()[0],
                "withdrawn",
            )
            self.assertEqual(
                reopened.execute(
                    "SELECT COUNT(*) FROM social_authorizations WHERE relationship_id=?",
                    (rid,),
                ).fetchone()[0],
                0,
            )
        self.assertEqual(self.present(disabled)[0], 200)
        self.assertTrue(self.search(self.b))

    def test_identity_role_and_input_rejections(self):
        self.assertEqual(self.request("/v1/relationships", {"target": self.target}, {})[0], 401)
        self.assertEqual(
            self.request("/v1/relationships", {"target": self.target}, self.agent)[0],
            403,
        )
        self.assertEqual(
            self.request(
                "/v1/relationships",
                {"target": {"tenant_id": "t1", "domain_id": "d1", "actor": "alice"}},
            )[0],
            400,
        )
        self.assertEqual(self.request("/v1/relationships", {"target": {"tenant_id": "t2"}})[0], 400)
        rid, mid = self.connected(), self.intent()
        for extra in (
            {"purposes": []},
            {"purposes": ["search", "search"]},
            {"purposes": ["commercial"]},
            {"ttl_seconds": True},
            {"ttl_seconds": 0},
            {"memory_id": []},
            {"purposes": [{}]},
        ):
            with self.subTest(extra=extra):
                self.assertEqual(self.share(rid, mid, **extra)[0], 400)
        self.assertEqual(self.share(rid, mid)[0], 400)
        profile = self.profile(mid)
        for body in (
            {"enabled": "true"},
            {"audience": "everyone"},
            {"expected_revision": "0"},
        ):
            with self.subTest(body=body):
                self.assertEqual(
                    self.action(
                        "layer_profile_set",
                        {
                            "memory_id": profile["memory_id"],
                            "expected_revision": profile["revision"],
                            "enabled": True,
                            "audience": "contacts",
                            **body,
                        },
                    )[0],
                    400,
                )
        self.assertIn(self.present(profile)[0], (200,))
        self.assertIn(
            self.action(
                "layer_profile_set",
                {
                    "memory_id": profile["memory_id"],
                    "expected_revision": profile["revision"],
                    "enabled": True,
                    "audience": "contacts",
                },
                self.b,
            )[0],
            (403, 404),
        )
        reader = {"Authorization": "Bearer " + self.composition["keys"].create("t2", "d2", "bob", role="reader")}
        self.assertEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "revoke"}, reader)[0],
            403,
        )
        self.assertIn(
            self.action(
                "layer_profile_create",
                {"content": "contactshared", "source_ids": [mid]},
                self.agent,
            )[0],
            (403, 404),
        )

    def test_candidates_private_memories_and_profiles_are_not_implicitly_published(
        self,
    ):
        rid = self.connected()
        candidate = self.intent(origin="agent_candidate")
        private = self.intent(visibility="L1")
        self.assertEqual(self.share(rid, candidate)[0], 400)
        self.assertEqual(self.share(rid, private)[0], 400)
        self.profile(private)
        self.assertEqual(self.search(self.b), [])
        self.assertEqual(self.context_items(self.b), [])

    def test_sensitive_expiry_and_source_reclassification_invalidate_derived_access(
        self,
    ):
        self.connected()
        mid = self.intent()
        status, _ = self.sensitive_grant(mid)
        self.assertEqual(status, 200)
        self.composition["db"].execute("UPDATE sensitive_permissions SET expires_at=?", (time.time() - 1,))
        self.assertEqual(self.search(self.agent), [])
        self.assertEqual(self.context_items(self.agent), [])
        self.assertEqual(self.sensitive_grant(mid)[0], 200)
        profile = self.published(mid)
        self.success(
            "layer_classify",
            {"memory_id": mid, "memory_layer": "factual", "confirm": True},
        )
        self.assertEqual(self.search(self.b), [])
        self.assertEqual(self.context_items(self.b), [])
        self.assertEqual(
            self.composition["db"].query("SELECT COUNT(*) n FROM sensitive_permissions WHERE status='active'")[0]["n"],
            0,
        )
        self.assertEqual(self.present(profile)[0], 400)

    def _install_sensitive_audit_failure(self):
        self.composition["db"].execute(
            "CREATE TRIGGER reject_context_share BEFORE INSERT ON audit_log "
            "WHEN NEW.action='layer.sensitive_grant' BEGIN SELECT "
            "RAISE(ABORT,'synthetic transaction rejection'); END"
        )

    @skip_on_pg()
    def test_sensitive_grant_audit_failure_rolls_back_permission(self):
        self.connected()
        mid = self.intent()
        self._install_sensitive_audit_failure()
        self.assertGreaterEqual(self.sensitive_grant(mid)[0], 500)
        self.assertEqual(self.composition["db"].query("SELECT * FROM sensitive_permissions"), [])
        self.assertEqual(self.composition["db"].query("SELECT * FROM social_authorizations"), [])
        self.assertEqual(self.search(self.agent), [])

    def _install_revoke_audit_failure(self):
        self.composition["db"].execute(
            "CREATE TRIGGER reject_social_audit BEFORE INSERT ON audit_log "
            "WHEN NEW.action='social.revoke' BEGIN SELECT RAISE(ABORT,'synthetic audit rejection'); END"
        )

    @skip_on_pg()
    def test_audit_failure_rolls_back_relationship_and_revocation(self):
        rid, mid = self.connected(), self.intent()
        self.published(mid)
        self._install_revoke_audit_failure()
        self.assertGreaterEqual(
            self.request(f"/v1/relationships/{rid}/respond", {"decision": "revoke"})[0],
            500,
        )
        self.assertEqual(
            self.composition["db"].query("SELECT state FROM social_relationships")[0]["state"],
            "accepted",
        )
        self.assertTrue(self.search(self.b))

    def test_concurrent_profile_enable_and_contact_revoke_cannot_leave_contact_access(
        self,
    ):
        rid, mid = self.connected(), self.intent()
        profile = self.profile(mid)
        with ThreadPoolExecutor(max_workers=2) as pool:
            enabled = pool.submit(self.present, profile)
            revoked = pool.submit(
                self.request,
                f"/v1/relationships/{rid}/respond",
                {"decision": "revoke"},
                self.b,
            )
            self.assertEqual(enabled.result()[0], 200)
            self.assertEqual(revoked.result()[0], 200)
        self.assertEqual(
            self.composition["db"].query("SELECT state FROM social_relationships")[0]["state"],
            "revoked",
        )
        self.assertEqual(self.search(self.b), [])
        self.assertEqual(self.context_items(self.b), [])
        self.assertTrue(self.composition["audit"].verify()["ok"])

    def test_duplicate_invites_and_spoofed_actor_do_not_change_the_inviter(self):
        rid = self.invite()
        status, out = self.request(
            "/v1/relationships",
            {"target": self.target, "actor": "bob", "tenant_id": "t2"},
        )
        self.assertEqual(status, 200, out)
        self.assertEqual(out["relationship_id"], rid)
        self.assertEqual(out["inviter"], {"tenant_id": "t1", "domain_id": "d1", "actor": "alice"})
        self.assertEqual(
            self.composition["db"].query("SELECT COUNT(*) n FROM social_relationships")[0]["n"],
            1,
        )
        self.assertEqual(self.request("/v1/relationships?limit=0")[0], 400)
        self.assertEqual(
            self.request("/v1/relationships?limit=1")[1]["items"][0]["relationship_id"],
            rid,
        )

    def test_low_ceiling_owner_cannot_publish_from_a_higher_level_source(self):
        self.connected()
        mid = self.intent(visibility="L3")
        key = self.composition["keys"].create("t1", "d1", "alice", role="admin", visibility_ceiling="L2")
        headers = {"Authorization": "Bearer " + key}
        self.assertIn(
            self.action(
                "layer_profile_create",
                {"content": "contactshared", "source_ids": [mid]},
                headers,
            )[0],
            (403, 404),
        )
        self.assertIn(
            self.action(
                "layer_classify",
                {"memory_id": mid, "memory_layer": "factual", "confirm": True},
                headers,
            )[0],
            (403, 404),
        )
        self.assertEqual(self.composition["db"].query("SELECT * FROM social_authorizations"), [])
