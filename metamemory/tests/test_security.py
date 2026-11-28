"""P2 安全基线验收：AES-256-GCM 原语 / DEK/KEK 两层密钥 / 原文层加密 / 备份。"""

import os
import tempfile
import unittest
from pathlib import Path

from common import make_tenant  # noqa: F401  sys.path 引导

from metamemory.memory.domain.models import MemoryEpisode
from metamemory.memory.domain.persist import PersistentMemoryStore
from metamemory_framework.security.crypto import AesGcm, InvalidTag


class TestAesGcm(unittest.TestCase):
    def test_roundtrip_and_tamper_detection(self):
        """往返一致；篡改密文/标签/AAD 任一项 → InvalidTag（恒时比较防计时侧信道）。"""
        key = os.urandom(32)
        nonce = os.urandom(12)
        cipher = AesGcm(key)
        data = cipher.encrypt(nonce, "敏感原文".encode(), aad=b"ep_1")
        self.assertEqual(cipher.decrypt(nonce, data, aad=b"ep_1").decode("utf-8"), "敏感原文")
        with self.assertRaises(InvalidTag):  # 篡改密文
            bad = bytearray(data)
            bad[0] ^= 0x01
            cipher.decrypt(nonce, bytes(bad), aad=b"ep_1")
        with self.assertRaises(InvalidTag):  # 篡改标签
            bad = bytearray(data)
            bad[-1] ^= 0x01
            cipher.decrypt(nonce, bytes(bad), aad=b"ep_1")
        with self.assertRaises(InvalidTag):  # AAD 不符
            cipher.decrypt(nonce, data, aad=b"ep_2")
        with self.assertRaises(ValueError):  # nonce 长度合同（96-bit）
            cipher.encrypt(os.urandom(8), b"x")

    def test_legacy_gcm_format_compatibility(self):
        # 旧后端的 AES-256-GCM 零密钥/零 nonce 格式，替换后必须保持可解密。
        ciphertext = bytes.fromhex("cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919")
        self.assertEqual(AesGcm(bytes(32)).decrypt(bytes(12), ciphertext), bytes(16))
        self.assertEqual(AesGcm(bytes(32)).encrypt(bytes(12), bytes(16)), ciphertext)


class TestDekKek(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        os.environ.pop("METAMEMORY_KEK", None)

    def tearDown(self):
        self._tmp.cleanup()
        os.environ.pop("METAMEMORY_KEK", None)

    def test_kek_file_created_with_tight_permissions(self):
        """KEK 与数据分离：自动生成落 var/keys/kek，权限 0600；env 优先。"""
        from metamemory_framework.security.dek import TenantKeyStore
        from metamemory_framework.stores.sqlite_impl import SqliteDb

        store = TenantKeyStore(SqliteDb(":memory:", schemas=[]), self.data_dir)
        store.get("t1")
        kek_file = self.data_dir / "keys" / "kek"
        self.assertTrue(kek_file.exists())
        self.assertEqual(kek_file.stat().st_mode & 0o777, 0o600)
        os.environ["METAMEMORY_KEK"] = os.urandom(32).hex()
        store2 = TenantKeyStore(SqliteDb(":memory:", schemas=[]), self.data_dir)
        self.assertEqual(store2._kek, bytes.fromhex(os.environ["METAMEMORY_KEK"]))

    def test_rotation_and_lazy_reencrypt(self):
        """轮转：新版本入历史；旧密文按版本解密（惰性重加密）；写路径即用新版。"""
        from metamemory_framework.security.dek import TenantKeyStore
        from metamemory_framework.stores.sqlite_impl import SqliteDb

        db = SqliteDb(":memory:", schemas=[])
        store = TenantKeyStore(db, self.data_dir)
        cipher_v1 = store.get("t1")
        self.assertEqual(store.current_version("t1"), 1)
        new_version = store.rotate("t1")
        self.assertEqual(new_version, 2)
        self.assertEqual(store.current_version("t1"), 2)
        # 旧版本仍可解（历史保留）
        self.assertIsInstance(store.get("t1", 1), type(cipher_v1))
        # 数据解密按版本走：v1 密文可解
        import secrets

        nonce = secrets.token_bytes(12)
        blob_v1 = nonce + cipher_v1.encrypt(nonce, "旧版密文".encode(), aad=b"t1")
        plain = store.get("t1", 1).decrypt(blob_v1[:12], blob_v1[12:], aad=b"t1")
        self.assertEqual(plain.decode(), "旧版密文")

    def test_rotated_key_decrypts_after_keystore_recreation(self):
        from metamemory_framework.security.dek import TenantKeyStore
        from metamemory_framework.stores.sqlite_impl import SqliteDb

        db = SqliteDb(":memory:")
        self.addCleanup(db.close)
        original = TenantKeyStore(db, self.data_dir)
        original.get("t1")
        version = original.rotate("t1")
        nonce = os.urandom(12)
        ciphertext = original.get("t1", version).encrypt(nonce, b"persisted")
        reopened = TenantKeyStore(db, self.data_dir)
        self.assertEqual(reopened.get("t1", version).decrypt(nonce, ciphertext), b"persisted")


class TestEpisodeEncryptionAtRest(unittest.TestCase):
    def test_plaintext_never_touches_disk(self):
        """原文层加密：落库 content 列为空、真源=密文；重启经 DEK 解密读回。"""
        tmp = Path(tempfile.mkdtemp())
        store = PersistentMemoryStore(tmp / "metamemory.db")
        store.add_episode(
            MemoryEpisode(
                episode_id="ep_enc",
                tenant_id="t1",
                domain_id="d1",
                source_uri="u://enc",
                content="这是绝密原文：电话 13800138000",
                actor="alice",
                occurred_at="2026-09-27T10:00:00+08:00",
            )
        )
        row = store.db.query(
            "SELECT content, content_encrypted, content_key_version, content_hash FROM "
            "memory_episodes WHERE episode_id='ep_enc'"
        )[0]
        self.assertIsNone(row["content"])  # 明文不落盘
        self.assertIsNone(row["content"] or None)
        self.assertNotIn("13800138000", bytes(row["content_encrypted"]).decode("latin-1"))
        self.assertIsNotNone(row["content_encrypted"])
        # 重启：KEK（同目录）解开密文 → 内存工作副本恢复明文
        reopened = PersistentMemoryStore(tmp / "metamemory.db")
        self.assertIn("13800138000", reopened.episodes["ep_enc"].content)
        # 查重指纹不受加密影响（content_hash 为明文指纹列）
        self.assertEqual(reopened.episodes["ep_enc"].content_hash(), row["content_hash"])

    def test_memory_store_is_exempt(self):
        """:memory: 实例无落盘 → 无加密对象（三分离边界，非降级路径）。"""
        store = PersistentMemoryStore(":memory:")
        self.assertIsNone(store.keystore)


if __name__ == "__main__":
    unittest.main()
