"""生产阻塞回归：真实数据库约束/事务、独立连接和 TCP HTTP；没有替身。"""

import sqlite3
import threading
import time
from dataclasses import replace

from common import HttpIntegrationCase, IntegrationCase, skip_on_pg

import bootstrap
from metamemory.memory.domain.models import AssociationEdge, PublishedItem
from metamemory.memory.protocol.governance import manage_forget
from metamemory.memory.query.recall import query_recall
from metamemory_framework.container.types import Evolution
from metamemory_framework.security.context import make_tenant
from metamemory_framework.stores.sqlite_impl import LeaseLost


class TestProductionTransactions(IntegrationCase):
    def second_composition(self):
        other = bootstrap.build_composition(config=self.composition_config())
        self.addCleanup(bootstrap.close_composition, other)
        return other

    def composition_config(self):
        from metamemory.config import MetaMemoryConfig

        return MetaMemoryConfig.from_dict(self.composition["config"])

    @skip_on_pg()
    def test_nested_execute_does_not_commit_outer_transaction(self):
        db = self.composition["db"]
        published = []
        with self.assertRaises(sqlite3.IntegrityError), db.transaction():
            db.execute("INSERT INTO kv_counters VALUES('transaction.probe',1)")
            with db.transaction():
                db.execute("UPDATE kv_counters SET value=2 WHERE name='transaction.probe'")
                db.after_commit(lambda: published.append(True))
            db.execute("INSERT INTO kv_counters VALUES('transaction.probe',3)")
        self.assertEqual(db.query("SELECT * FROM kv_counters WHERE name='transaction.probe'"), [])
        self.assertEqual(published, [])

    @skip_on_pg()
    def test_acceptance_failure_rolls_back_original_task_key_and_outbox(self):
        db = self.composition["db"]
        db.execute("CREATE TRIGGER reject_task BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT,'task rejected'); END")
        event = self.document_event()
        with self.assertRaises(sqlite3.IntegrityError):
            self.call(self.composition["protocol"]["add"], {"event": event})
        self.assertEqual(len(self.store.episodes), 0)
        for table in ("tasks", "outbox_events", "audit_log", "metering_events"):
            self.assertEqual(db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"], 0)
        db.execute("DROP TRIGGER reject_task")
        self.assertTrue(self.call(self.composition["protocol"]["add"], {"event": event})[0])
        other = self.second_composition()
        self.assertEqual(next(iter(other["store"].episodes.values())).content, event["content"])

    def test_concurrent_same_source_accepts_once_and_counts_once(self):
        from api.app import build_context

        other = self.second_composition()
        event, barrier, results, errors = self.document_event(), threading.Barrier(2), [], []

        def accept(comp):
            try:
                barrier.wait(timeout=5)
                out = {}
                ok = comp["protocol"]["add"](
                    {"event": event},
                    out,
                    build_context(comp, self.tenant),
                    self.tenant,
                    comp["console_metrics"],
                    Evolution(),
                )
                results.append((ok, out))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=accept, args=(comp,)) for comp in (self.composition, other)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        self.assertTrue(all(ok for ok, _ in results))
        self.assertEqual(len({out["task_id"] for _, out in results}), 1)
        self.assertEqual(len(self.store.episodes), 1)
        self.assertEqual(self.composition["db"].query("SELECT COUNT(*) AS n FROM tasks")[0]["n"], 1)
        self.assertEqual(
            self.composition["db"].query(
                "SELECT SUM(quantity) AS n FROM metering_events WHERE dimension='storage.events'"
            )[0]["n"],
            1,
        )

    def test_reader_observes_other_connection_update_and_deletion(self):
        entry = self.seed_entry()
        other = self.second_composition()
        self.assertIn(entry.entry_id, other["store"].entries)
        self.store.add_entry(replace(entry, strength=0.4))
        self.assertEqual(other["store"].entries[entry.entry_id].strength, 0.4)
        self.store.hard_forget(entry.entry_id)
        self.assertNotIn(entry.entry_id, other["store"].entries)

    def test_upsert_preserves_related_rows_and_indexes_once(self):
        entry = self.seed_entry()
        from metamemory.memory.domain.models import IntentRecord

        self.store.save_intent(
            IntentRecord(entry_id=entry.entry_id, intent_id="intent_" + entry.entry_id, state="active")
        )
        self.store.save_published(PublishedItem("pub_integrity", entry.entry_id, "L5", ["assist"]))
        self.store.add_entry(replace(entry, strength=0.7))
        self.assertIn(entry.entry_id, self.store.intents)
        self.assertIn("pub_integrity", self.store.published)
        rows = self.composition["db"].query(
            "SELECT COUNT(*) AS n FROM fts_docs WHERE ns='entries' AND doc_id=?", (entry.entry_id,)
        )
        self.assertEqual(rows[0]["n"], 1)

    @skip_on_pg()
    def test_index_failure_rolls_back_entry(self):
        entry = self.seed_entry()
        self.composition["db"].execute("DROP TABLE fts_docs")
        with self.assertRaises(sqlite3.OperationalError):
            self.store.add_entry(replace(entry, object_value=entry.object_value + "\n"))
        self.assertEqual(self.store.entries[entry.entry_id].object_value, entry.object_value)

    def test_hard_forget_invalidates_derived_and_all_materialized_indexes(self):
        entry = self.seed_entry()
        derived = replace(entry, entry_id=self.store.next_id("mem"))
        self.store.add_entry(derived)
        self.store.add_edge(
            AssociationEdge(
                self.store.next_id("edge"),
                "derived",
                derived.entry_id,
                entry.entry_id,
                evidence={"source_ids": [entry.entry_id]},
            )
        )
        self.store.hard_forget(entry.entry_id)
        self.assertTrue(self.store.entries[derived.entry_id].stale)
        self.assertFalse(any(e.src_id == entry.entry_id or e.dst_id == entry.entry_id for e in self.store.edges))
        self.assertEqual(self.composition["db"].query("SELECT * FROM fts_docs WHERE doc_id=?", (entry.entry_id,)), [])

    def test_expired_worker_cannot_write_after_another_worker_claims(self):
        journal = self.composition["journal"]
        task = self.composition["engine"].submit(self.composition["flows"]["recompute"], tenant_id="t1")
        self.assertTrue(journal.claim_task(task, "first"))
        journal.db.execute("UPDATE tasks SET lease_expires_at=? WHERE id=?", (time.time() - 1, task))
        self.assertFalse(journal.renew_lease(task, "first"))
        other = self.second_composition()
        self.assertTrue(other["journal"].claim_task(task, "second"))
        with journal.db.fenced(task, "first"), self.assertRaises(LeaseLost):
            journal.db.execute("INSERT INTO kv_counters VALUES('stale.worker.write',1)")
        journal.release_lease(task, "first", "succeeded")
        self.assertEqual(journal.load_task(task)["status"], "running")
        other["journal"].release_lease(task, "second", "succeeded")
        self.assertFalse(journal.claim_task(task, "third"))


class TestProductionIsolation(IntegrationCase):
    def test_foreign_candidates_cannot_displace_owner_before_limit(self):
        entry = self.seed_entry()
        foreign = replace(entry, entry_id=self.store.next_id("mem"), tenant_id="t_other")
        from common import tenant_scope

        from metamemory_framework.security.context import make_tenant as mk
        with tenant_scope(mk("t_other", entry.domain_id, "bob")):
            self.store.add_entry(foreign)
        ok, out = self.call(query_recall, {"query": "MetaMemory", "episode_ref": entry.anchor_episode})
        self.assertTrue(ok)
        self.assertEqual({c["memory_id"] for c in out["candidates"]}, {entry.entry_id})
        self.assertEqual(
            self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})[1]["items"][0]["memory_id"],
            entry.entry_id,
        )

    def test_domain_isolation_in_recall_context_and_raw_grep(self):
        entry = self.seed_entry()
        self.tenant = make_tenant("t1", "d_other", "alice")
        for mode in ("fused", "grep"):
            ok, out = self.call(
                self.composition["protocol"]["search"],
                {"query": "MetaMemory", "episode_ref": entry.anchor_episode, "mode": mode},
            )
            self.assertTrue(ok)
            self.assertEqual(out["items"], [])

    def test_grant_is_bound_to_issuer_recipient_tenant_and_purpose(self):
        from metamemory.memory.protocol.layers import layer_profile_create, layer_profile_set

        entry = self.seed_entry()
        entry = replace(entry, tenant_id="issuer", domain_id="issuer-domain", visibility="L2")
        from common import tenant_scope

        from metamemory_framework.security.context import make_tenant as mk
        with tenant_scope(mk("issuer", "issuer-domain", "alice")):
            self.store.add_entry(entry)
        registry = self.composition["authz"]
        grant = registry.grant(
            "t1:alice", entry.entry_id, "L2", "assist", tenant_id="issuer", domain_id="issuer-domain"
        )
        self.assertIsNotNone(
            registry.active_for("alice", entry.entry_id, "t1", "issuer", "assist", "issuer-domain", "d1")
        )
        self.assertIsNone(
            registry.active_for("alice", entry.entry_id, "t_else", "issuer", "assist", "issuer-domain", "d1")
        )
        self.assertIsNone(registry.active_for("alice", entry.entry_id, "t1", "issuer", "other", "issuer-domain", "d1"))
        query = {"query": "MetaMemory", "scope": "network", "purpose": "assist"}
        # This genuine legacy grant remains valid as a record but cannot override the private layer ceiling.
        self.assertEqual(self.call(self.composition["protocol"]["search"], query)[1]["items"], [])
        registry.revoke(grant.auth_id)
        self.assertIsNone(registry.active_for("alice", entry.entry_id, "t1", "issuer", "assist", "issuer-domain", "d1"))
        self.tenant = make_tenant("issuer", "issuer-domain", "alice")
        ok, draft = self.call(
            layer_profile_create,
            {"content": "MetaMemory explicitly reviewed public profile", "source_ids": [entry.entry_id]},
        )
        self.assertTrue(ok, draft)
        ok, published = self.call(
            layer_profile_set,
            {
                "memory_id": draft["memory_id"],
                "enabled": True,
                "audience": "public",
                "expected_revision": draft["revision"],
            },
        )
        self.assertTrue(ok, published)
        self.tenant = make_tenant("t1", "d1", "alice")
        items = self.call(self.composition["protocol"]["search"], {**query, "purpose": "search"})[1]["items"]
        self.assertEqual({item["memory_id"] for item in items}, {draft["memory_id"]})
        self.assertNotIn(entry.entry_id, str(items))

    def test_unrelated_issuer_wildcard_grant_cannot_open_other_tenant(self):
        entry = self.seed_entry()
        from common import tenant_scope

        from metamemory_framework.security.context import make_tenant as mk
        with tenant_scope(mk("owner", entry.domain_id, "alice")):
            self.store.add_entry(replace(entry, tenant_id="owner", visibility="L2"))
        self.composition["authz"].grant("t1:alice", "*", "L2", "assist", tenant_id="unrelated")
        self.assertEqual(
            self.call(
                self.composition["protocol"]["search"], {"query": "MetaMemory", "purpose": "assist", "scope": "network"}
            )[1]["items"],
            [],
        )

    def test_invalid_deny_rule_fails_closed_before_rerank(self):
        entry = self.seed_entry()
        self.composition["db"].execute(
            "INSERT INTO vision_rules VALUES('broken',?,'deny','{',1,?)", (entry.domain_id, "2026-11-07")
        )
        self.assertEqual(self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})[1]["items"], [])

    def test_l4_search_returns_only_published_projection(self):
        from metamemory.memory.protocol.layers import layer_profile_create, layer_profile_set

        source = self.seed_entry()
        summary = "MetaMemory"
        ok, draft = self.call(layer_profile_create, {"content": summary, "source_ids": [source.entry_id]})
        self.assertTrue(ok, draft)
        ok, published = self.call(
            layer_profile_set,
            {
                "memory_id": draft["memory_id"],
                "enabled": True,
                "audience": "public",
                "expected_revision": draft["revision"],
            },
        )
        self.assertTrue(ok, published)
        profile = self.store.entries[draft["memory_id"]]
        self.store.set_entry_visibility(replace(profile, visibility="L4"))
        # Explicit publication repository input, not a substituted summary model.
        self.store.save_published(
            PublishedItem(
                "pub_projection", profile.entry_id, "L4", ["assist"], "published", time.time(), summary=summary
            )
        )
        self.tenant = make_tenant("reader-tenant", "reader-domain", "visitor")
        query = {"query": "MetaMemory", "purpose": "assist", "scope": "public"}
        items = self.call(self.composition["protocol"]["search"], query)[1]["items"]
        self.assertEqual([i["content"] for i in items], [summary])
        self.assertNotEqual(items[0]["content"], source.object_value)
        self.assertNotIn(source.entry_id, str(items))
        self.assertNotIn(source.anchor_episode, str(items))
        other_items = self.call(self.composition["protocol"]["search"], {**query, "purpose": "other"})[1]["items"]
        self.assertEqual(other_items, [])
        self.store.set_entry_visibility(replace(self.store.entries[profile.entry_id], visibility="L1"))
        self.assertEqual(self.call(self.composition["protocol"]["search"], query)[1]["items"], [])

    def test_other_tenant_cannot_delete_or_correct_record(self):
        entry = self.seed_entry()
        self.tenant = make_tenant("other", "d1", "alice")
        ok, _ = self.call(manage_forget, {"memory_id": entry.entry_id, "mode": "hard"})
        self.assertFalse(ok)
        self.assertIn(entry.entry_id, self.store.entries)

    @skip_on_pg()
    def test_vector_store_reads_other_connection_and_deletion(self):
        from metamemory_framework.stores.sqlite_impl import SqliteDb, SqliteVectorStore

        entry = self.seed_entry()
        db = SqliteDb(self.composition["db_path"])
        self.addCleanup(db.close)
        other = SqliteVectorStore(db)
        self.store.set_entry_embedding(replace(entry, embedding=[1.0, 0.0], embedding_model=""))
        self.assertEqual(other.search("entries", [1.0, 0.0])[0]["id"], entry.entry_id)
        self.store.hard_forget(entry.entry_id)
        self.assertEqual(other.search("entries", [1.0, 0.0]), [])


class TestProductionHttp(HttpIntegrationCase):
    def test_no_key_bootstrap_is_closed(self):
        self.composition["db"].execute("DELETE FROM api_keys")
        self.assertEqual(self.request("/v1/search", {"query": "MetaMemory"}, headers={})[0], 401)

    def test_reader_cannot_write_via_mcp(self):
        key = self.composition["keys"].create("t1", "d1", "reader", role="reader")
        status, out = self.request(
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "memory.add", "arguments": self.document_event()},
            },
            {"Authorization": "Bearer " + key},
        )
        self.assertEqual(status, 200)
        self.assertTrue(out["result"]["isError"])
        self.assertEqual(len(self.store.episodes), 0)

    def test_other_tenant_admin_cannot_read_task_or_sse(self):
        _, accepted = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        key = self.composition["keys"].create("other", "d1", "alice", role="admin")
        headers = {"Authorization": "Bearer " + key}
        for suffix in ("", "/events"):
            status, _ = self.request("/v1/tasks/" + accepted["task_id"] + suffix, headers=headers)
            self.assertEqual(status, 404)

    def test_liveness_and_readiness_reports_unconfigured_gateway(self):
        self.assertEqual(self.request("/health/live", headers={})[0], 200)
        status, out = self.request("/health/ready", headers={})
        self.assertEqual(status, 503)
        self.assertFalse(out["inference_configured"])

    def test_sse_replays_persistent_events_from_another_composition(self):
        self.context.config["processing"]["mode"] = "model"
        from api.app import build_context
        from metamemory.config import MetaMemoryConfig

        other = bootstrap.build_composition(config=MetaMemoryConfig.from_dict(self.composition["config"]))
        self.addCleanup(bootstrap.close_composition, other)
        _, accepted = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        other["engine"].run_flow(
            {"task_id": accepted["task_id"]},
            {},
            build_context(other, self.tenant),
            self.tenant,
            other["console_metrics"],
            Evolution(),
        )
        status, text = self.request("/v1/tasks/" + accepted["task_id"] + "/events")
        self.assertEqual(status, 200)
        self.assertIn('"status": "failed"', text)
        self.assertIn("event: done", text)


class TestProductionMigrations(IntegrationCase):
    @skip_on_pg()
    def test_migrations_are_idempotent_and_checksum_protected(self):
        from pathlib import Path

        directory = Path(self._tmp.name) / "migrations"
        directory.mkdir()
        path = directory / "900-integrity-probe.sql"
        path.write_text("CREATE TABLE migration_probe (id INTEGER PRIMARY KEY);\n")
        db = self.composition["db"]
        db.migrate(directory)
        db.migrate(directory)
        self.assertEqual(len(db.query("SELECT name FROM schema_migrations WHERE name=?", (path.name,))), 1)
        path.write_text("CREATE TABLE migration_changed (id INTEGER PRIMARY KEY);\n")
        with self.assertRaises(RuntimeError):
            db.migrate(directory)
        self.assertEqual(db.query("SELECT name FROM sqlite_master WHERE name='migration_changed'"), [])

    @skip_on_pg()
    def test_failed_migration_rolls_back_ddl(self):
        from pathlib import Path

        directory = Path(self._tmp.name) / "migrations"
        directory.mkdir()
        path = directory / "901-rejected.sql"
        path.write_text(
            "CREATE TABLE migration_probe (id INTEGER PRIMARY KEY);\nINSERT INTO table_that_does_not_exist VALUES(1);\n"
        )
        with self.assertRaises(sqlite3.OperationalError):
            self.composition["db"].migrate(directory)
        self.assertEqual(
            self.composition["db"].query("SELECT name FROM sqlite_master WHERE name='migration_probe'"), []
        )

    def test_api_rate_limit_is_shared_by_connections(self):
        from api.app import RateLimiter
        from metamemory_framework.stores.sqlite_impl import SqliteDb

        db = SqliteDb(self.composition["db_path"])
        self.addCleanup(db.close)
        first, second = RateLimiter(self.composition["db"], max_requests=1), RateLimiter(db, max_requests=1)
        self.assertTrue(first.allow(self.tenant.tenant_id)[0])
        self.assertFalse(second.allow(self.tenant.tenant_id)[0])

    def test_cache_namespaces_separate_tenants_and_models(self):
        import hashlib

        from common import REPO_ROOT

        cache = self.composition["call_cache"]
        cfg = self.composition["config"]["inference"]
        scoped = cache.scoped("t1", cfg)
        digest = hashlib.sha256((REPO_ROOT / "README.md").read_bytes()).hexdigest()
        value = {"document_digest": digest}
        scoped.store("document.digest", digest, "v1", value)
        self.assertEqual(scoped.lookup("document.digest", digest, "v1"), value)
        self.assertIsNone(cache.scoped("other", cfg).lookup("document.digest", digest, "v1"))
        self.assertIsNone(cache.scoped("t1", {**cfg, "model": digest}).lookup("document.digest", digest, "v1"))


class TestProductionRequestBounds(HttpIntegrationCase):
    def test_large_body_rejected_before_ingest(self):
        import http.client
        import json
        from urllib.parse import urlparse

        from common import REPO_ROOT

        body = self.document_event()
        body["content"] = (REPO_ROOT / "README.md").read_text() * 300
        data = json.dumps(body).encode()
        address = urlparse(self.base)
        connection = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/v1/memories")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(len(data)))
        connection.putheader("Expect", "100-continue")
        connection.putheader("Authorization", "Bearer " + self.api_key)
        connection.endheaders()
        response = connection.getresponse()
        self.assertEqual(response.status, 413)
        self.assertEqual(len(self.store.episodes), 0)

    def test_key_visibility_ceiling_applies_to_search_and_direct_read(self):
        entry = self.seed_entry()
        self.store.set_entry_visibility(replace(entry, visibility="L3"))
        key = self.composition["keys"].create("t1", "d1", "alice", role="reader", visibility_ceiling="L2")
        headers = {"Authorization": "Bearer " + key}
        self.assertEqual(self.request("/v1/search", {"query": "MetaMemory"}, headers)[1]["items"], [])
        self.assertEqual(self.request("/v1/memories/" + entry.entry_id, headers=headers)[0], 404)


class TestProductionIdentityBoundaries(HttpIntegrationCase):
    def test_agent_cannot_declare_active_intent_or_confirm_own_candidate(self):
        key = self.composition["keys"].create("t1", "d1", "agent", role="agent")
        headers = {"Authorization": "Bearer " + key}
        status, result = self.request(
            "/v1/intents", {"content": self.document_event()["content"], "origin": "declared"}, headers
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["state"], "candidate")
        status, _ = self.request("/v1/intents/" + result["intent_id"] + "/confirm", {"decision": "confirm"}, headers)
        self.assertEqual(status, 403)

    def test_same_tenant_other_domain_cannot_read_raw_task_and_confirm_card(self):
        _, accepted = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        _, declared = self.request("/v1/intents", {"content": self.document_event()["content"]})
        key = self.composition["keys"].create("t1", "other-domain", "alice", role="admin")
        headers = {"Authorization": "Bearer " + key}
        for path in (
            "/v1/tasks/" + accepted["task_id"],
            "/v1/tasks/" + accepted["task_id"] + "/events",
            "/v1/intents/" + declared["intent_id"] + "/confirm-card",
        ):
            self.assertEqual(self.request(path, headers=headers)[0], 404)
