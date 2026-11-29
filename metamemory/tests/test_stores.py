"""生产 Store 实现的实际读写。"""

from common import skip_on_pg, REPO_ROOT, IntegrationCase

from metamemory_framework.stores.fallbacks import (
    InMemoryCache,
    InMemoryLock,
    InMemoryPubSub,
    InMemoryQueue,
    InMemoryVector,
)
from metamemory_framework.stores.sqlite_impl import SqliteVectorStore


class TestStores(IntegrationCase):
    def test_fts_indexes_real_document(self):
        text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        fts = self.composition["fts"]
        fts.index("documents", "README", text)
        self.assertEqual(fts.search("documents", "MetaMemory", 5)[0]["id"], "README")
        self.assertEqual(fts.remove("documents", "README"), 1)
        self.assertEqual(fts.search("documents", "MetaMemory", 5), [])

    @skip_on_pg()
    def test_vector_persistence_uses_numerical_input(self):
        vectors = self.composition["vector_store"]
        vectors.upsert("numerical", [("x", [1.0, 0.0]), ("y", [0.0, 1.0])])
        reopened = SqliteVectorStore(self.composition["db"])
        self.assertEqual(reopened.search("numerical", [1.0, 0.0], 1)[0]["id"], "x")
        self.assertEqual(reopened.remove("numerical", "x"), 1)

    def test_lock_and_object_storage(self):
        lock = self.composition["lock_store"]
        self.assertTrue(lock.acquire("entry", 30))
        self.assertFalse(lock.acquire("entry", 30))
        lock.release("entry")
        self.assertTrue(lock.acquire("entry", 30))
        obj = self.composition["object_store"]
        contents = (REPO_ROOT / "README.md").read_bytes()
        obj.put("documents", "README.md", contents)
        self.assertEqual(obj.get("documents", "README.md"), contents)

    def test_inmemory_components_execute_actual_semantics(self):
        cache = InMemoryCache(capacity=2)
        cache.set("x", "readme")
        self.assertEqual(cache.get("x"), "readme")
        cache.invalidate_tag("x")
        self.assertIsNone(cache.get("x"))
        queue = InMemoryQueue()
        queue.enqueue("docs", {"id": "README"})
        self.assertEqual(queue.poll("docs"), [{"id": "README"}])
        lock = InMemoryLock()
        self.assertTrue(lock.acquire("x", 30))
        self.assertFalse(lock.acquire("x", 30))
        lock.release("x")
        vector = InMemoryVector()
        vector.upsert("n", [("x", [1.0, 0.0])])
        self.assertEqual(vector.search("n", [1.0, 0.0], 1)[0]["id"], "x")
        bus = InMemoryPubSub()
        received = []
        bus.subscribe("docs", received.append)
        bus.publish("docs", {"path": "README.md"})
        self.assertEqual(received, [{"path": "README.md"}])


class TestObjectBoundaries(IntegrationCase):
    def test_object_write_cannot_escape_data_directory(self):
        store = self.composition["object_store"]
        for bucket, key in (("../config", "metamemory.json"), ("docs", "../../src/overwrite.py"), ("/tmp", "x")):
            with self.subTest(bucket=bucket), self.assertRaises(ValueError):
                store.put(bucket, key, b"data")
