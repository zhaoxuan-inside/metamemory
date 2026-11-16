"""真实调用缓存对文档数据的持久化、键隔离与重启验证。"""

from common import IntegrationCase

from metamemory_framework.stores.sqlite_impl import SqliteCallCache


class TestCache(IntegrationCase):
    def test_document_roundtrip_and_version_isolation(self):
        cache = self.composition["call_cache"]
        document = {"document": self.document_event()["content"]}
        key = cache.input_hash(document)
        self.assertIsNone(cache.lookup("document", key, "v1"))
        cache.store("document", key, "v1", document)
        reopened = SqliteCallCache(self.composition["db"])
        self.assertEqual(reopened.lookup("document", key, "v1"), document)
        self.assertIsNone(reopened.lookup("document", key, "v2"))
