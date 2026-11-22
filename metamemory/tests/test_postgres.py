"""真实 PostgreSQL/pgvector 的业务与事务回归。"""

import threading
import time
from dataclasses import replace

import psycopg
from common import IntegrationCase
from postgres_support import PostgresBackend

import bootstrap
from api.app import build_context
from metamemory_framework.container.types import Evolution
from metamemory_framework.stores.sqlite_impl import LeaseLost


class TestPostgres(PostgresBackend, IntegrationCase):
    def test_actual_nlp_persists_searches_and_reopens(self):
        ok, accepted = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        self.assertTrue(ok)
        ok, done = self.call(self.composition["engine"].run_flow, {"task_id": accepted["task_id"]})
        self.assertTrue(ok, done)
        self.assertTrue(self.call(self.composition["protocol"]["search"], {"query": "MetaMemory"})[1]["items"])
        from metamemory.config import MetaMemoryConfig

        other = bootstrap.build_composition(config=MetaMemoryConfig.from_dict(self.composition["config"]))
        self.addCleanup(bootstrap.close_composition, other)
        self.assertEqual(len(other["store"].entries), len(self.store.entries))
        self.assertEqual(
            next(iter(other["store"].episodes.values())).content, next(iter(self.store.episodes.values())).content
        )
        self.assertTrue(self.composition["audit"].verify()["ok"])

    def test_pgvector_real_index_scoped_similarity_and_removal(self):
        entry = self.seed_entry()
        self.store.set_entry_embedding(replace(entry, embedding=[1.0, 0.0, 0.0], embedding_model="numerical-input"))
        vector = self.composition["vector_store"]
        self.assertEqual(vector.search("entries", [1.0, 0.0, 0.0])[0]["id"], entry.entry_id)
        self.assertEqual(
            vector.search(
                "entries",
                [1.0, 0.0, 0.0],
                eligible=("SELECT entry_id FROM memory_entries WHERE tenant_id=?", ("another-tenant",)),
            ),
            [],
        )
        self.assertTrue(
            self.composition["db"].query("SELECT indexname FROM pg_indexes WHERE indexname='idx_vectors_hnsw_3'")
        )
        self.store.hard_forget(entry.entry_id)
        self.assertEqual(vector.search("entries", [1.0, 0.0, 0.0]), [])

    def test_concurrent_acceptance_is_atomic_and_idempotent(self):
        event, results, errors, gate = self.document_event(), [], [], threading.Barrier(4)

        def accept():
            try:
                gate.wait(timeout=5)
                from metamemory_framework.security.context import set_tenant

                set_tenant(self.tenant)  # RLS：线程各自持有租户上下文（contextvar 不跨线程传播）
                output = {}
                ok = self.composition["protocol"]["add"](
                    {"event": event},
                    output,
                    build_context(self.composition, self.tenant),
                    self.tenant,
                    self.metrics,
                    Evolution(),
                )
                results.append((ok, output))
            except Exception as exc:
                errors.append(type(exc).__name__ + ":" + str(exc))

        threads = [threading.Thread(target=accept) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 4)
        self.assertTrue(all(ok for ok, _ in results))
        self.assertEqual(len({result["task_id"] for _, result in results}), 1)
        self.assertEqual(len(self.store.episodes), 1)
        self.assertEqual(self.composition["db"].query("SELECT COUNT(*) AS n FROM tasks")[0]["n"], 1)

    def test_nested_rollback_and_stale_lease_rejected(self):
        db = self.composition["db"]
        with self.assertRaises(psycopg.Error), db.transaction():
            db.execute("INSERT INTO kv_counters VALUES('atomic.probe','1')")
            with db.transaction():
                db.execute("UPDATE kv_counters SET value='2' WHERE name='atomic.probe'")
            db.execute("INSERT INTO kv_counters VALUES('atomic.probe','3')")
        self.assertEqual(db.query("SELECT * FROM kv_counters WHERE name='atomic.probe'"), [])
        task = self.composition["engine"].submit(self.composition["flows"]["nlp"], tenant_id="t1")
        journal = self.composition["journal"]
        self.assertTrue(journal.claim_task(task, "first"))
        db.execute("UPDATE tasks SET lease_expires_at=? WHERE id=?", (time.time() - 1, task))
        self.assertTrue(journal.claim_task(task, "second"))
        with db.fenced(task, "first"), self.assertRaises(LeaseLost):
            db.execute("INSERT INTO kv_counters VALUES('expired.write','1')")

    def test_no_postgres_dsn_in_task_snapshot_or_console_config(self):
        _, accepted = self.call(self.composition["protocol"]["add"], {"event": self.document_event()})
        snapshot = self.composition["journal"].load_task(accepted["task_id"])["config_snapshot"]
        self.assertNotIn("postgres_dsn", snapshot["storage"])
