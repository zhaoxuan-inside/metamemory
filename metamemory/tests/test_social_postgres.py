"""Contacts and profile presentation against actual PostgreSQL locks and rollback."""

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor

import common
from common import skip_on_pg  # noqa: F401 - establish project paths before PostgreSQL support

# isort: split
import psycopg
import test_social
from postgres_support import PostgresBackend

import bootstrap
from api.app import call_protocol
from metamemory.config import MetaMemoryConfig


class TestSocialPostgres(PostgresBackend, test_social.TestSocial):
    @skip_on_pg()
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
        other = bootstrap.build_composition(config=MetaMemoryConfig.from_dict(self.composition["config"]))
        self.addCleanup(bootstrap.close_composition, other)
        self.assertEqual(
            other["db"].query("SELECT state FROM social_relationships WHERE relationship_id=?", (rid,))[0]["state"],
            "accepted",
        )
        self.assertEqual(
            other["db"].query(
                "SELECT profile_state FROM memory_access WHERE entry_id=?",
                (draft["memory_id"],),
            )[0]["profile_state"],
            "withdrawn",
        )
        self.assertEqual(other["db"].query("SELECT COUNT(*) n FROM social_authorizations")[0]["n"], 0)
        self.assertEqual(self.present(disabled)[0], 200)
        self.assertTrue(self.context_items(self.b))

    def _reject_trigger(self, table, action, predicate):
        with psycopg.connect(self.composition["config"]["storage"]["postgres_dsn"]) as conn:
            conn.execute(
                "CREATE FUNCTION reject_social_write() RETURNS trigger LANGUAGE plpgsql AS $$ "
                "BEGIN IF " + predicate + " THEN RAISE EXCEPTION 'synthetic transaction rejection'; "
                "END IF; RETURN NEW; END $$"
            )
            conn.execute(
                f"CREATE TRIGGER reject_social_write BEFORE {action} ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION reject_social_write()"
            )

    def _install_sensitive_audit_failure(self):
        self._reject_trigger("audit_log", "INSERT", "NEW.action='layer.sensitive_grant'")

    def _install_revoke_audit_failure(self):
        self._reject_trigger("audit_log", "INSERT", "NEW.action='social.revoke'")

    def test_profile_derivation_and_source_classification_use_real_policy_lock(self):
        self.connected()
        mid = self.intent()
        dsn = self.composition["config"]["storage"]["postgres_dsn"]
        lock = int.from_bytes(
            hashlib.sha256(("memory-policy:" + mid).encode()).digest()[:8],
            "big",
            signed=True,
        )
        with psycopg.connect(dsn) as conn, ThreadPoolExecutor(max_workers=2) as pool:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock,))
            derived = pool.submit(
                self.action,
                "layer_profile_create",
                {
                    "content": "contactshared locked profile",
                    "source_ids": [mid],
                },
            )
            try:
                deadline = time.monotonic() + 5
                blocked = False
                while time.monotonic() < deadline:
                    if (
                        conn.execute(
                            "SELECT COUNT(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted"
                        ).fetchone()[0]
                        > 0
                    ):
                        blocked = True
                        break
                    time.sleep(0.02)
                self.assertTrue(
                    blocked,
                    "Profile derivation did not wait on the actual source policy lock",
                )
                self.assertFalse(derived.done())
                classified = pool.submit(
                    call_protocol,
                    self.composition,
                    "layer_classify",
                    {"memory_id": mid, "memory_layer": "factual", "confirm": True},
                    {"authorization": "Bearer " + self.api_key},
                )
                deadline = time.monotonic() + 5
                both_wait = False
                while time.monotonic() < deadline:
                    waiting = conn.execute(
                        "SELECT COUNT(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted"
                    ).fetchone()[0]
                    if waiting >= 2:
                        both_wait = True
                        break
                    time.sleep(0.02)
                self.assertTrue(both_wait, "Classification did not share the held source policy lock")
                self.assertFalse(classified.done())
            finally:
                conn.commit()
            status, profile = derived.result(timeout=10)
            self.assertEqual(status, 200, profile)
            self.assertTrue(classified.result(timeout=10)[1]["ok"])
        rows = self.composition["db"].query(
            "SELECT source_revision FROM profile_sources WHERE profile_id=?",
            (profile["memory_id"],),
        )
        current = self.store.entries[mid].policy_revision
        status, shown = self.present(profile)
        if rows[0]["source_revision"] != current:
            self.assertEqual(status, 400, shown)
            self.assertEqual(self.search(self.b), [])
        else:
            self.assertEqual(status, 200, shown)
            self.assertEqual(
                [item["memory_id"] for item in self.search(self.b)],
                [profile["memory_id"]],
            )
