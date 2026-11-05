"""P2 安全基线验收：AES-256-GCM 原语 / DEK/KEK 两层密钥 / 原文层加密 / 备份。"""
import os
import tempfile
import unittest
from pathlib import Path

from common import make_tenant  # noqa: F401  sys.path 引导
from metamemory.domain.models import MemoryEpisode
from metamemory.domain.persist import PersistentMemoryStore
from metamemory_framework.security.crypto import AesGcm, InvalidTag, _encrypt_block, _expand_key


class TestAesGcm(unittest.TestCase):
    def test_fips197_block_vector(self):
        """AES-256 单块：FIPS-197 官方向量（附录 C.3）。"""
        key = bytes(range(32))
        block = bytes.fromhex("00112233445566778899aabbccddeeff")
        self.assertEqual(_encrypt_block(_expand_key(key), block).hex(),
                         "8ea2b7ca516745bfeafc49904b496089")

    def test_roundtrip_and_tamper_detection(self):
        """往返一致；篡改密文/标签/AAD 任一项 → InvalidTag（恒时比较防计时侧信道）。"""
        key = os.urandom(32)
        nonce = os.urandom(12)
        cipher = AesGcm(key)
        data = cipher.encrypt(nonce, "敏感原文".encode("utf-8"), aad=b"ep_1")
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

    def test_cross_verify_with_reference(self):
        """与 cryptography 参考实现交叉验证（仅测试期依赖；运行时零第三方——_03 约束）。"""
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM as Reference
        except ImportError:  # pragma: no cover - 参考实现缺席时跳过（属性测试仍覆盖）
            self.skipTest("cryptography 参考实现不可用")
        cases: list[tuple[int, int]] = [(0, 0), (0, 1), (0, 16), (0, 33), (1, 0), (16, 0),
                                        (20, 32), (2, 31), (48, 512), (17, 17)]
        for aad_len, pt_len in cases:  # 边界矩阵：空/非空 × 齐/非齐块
            key = os.urandom(32)
            nonce = os.urandom(12)
            aad = os.urandom(aad_len)
            plaintext = os.urandom(pt_len)
            self.assertEqual(AesGcm(key).encrypt(nonce, plaintext, aad),
                             Reference(key).encrypt(nonce, plaintext, aad),
                             f"aad={aad_len} pt={pt_len}")
        for _ in range(100):  # 随机矩阵
            key = os.urandom(32)
            nonce = os.urandom(12)
            aad = os.urandom(os.urandom(1)[0] % 48)
            plaintext = os.urandom(os.urandom(1)[0] % 512)
            self.assertEqual(AesGcm(key).encrypt(nonce, plaintext, aad),
                             Reference(key).encrypt(nonce, plaintext, aad))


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


class TestEpisodeEncryptionAtRest(unittest.TestCase):
    def test_plaintext_never_touches_disk(self):
        """原文层加密：落库 content 列为空、真源=密文；重启经 DEK 解密读回。"""
        tmp = Path(tempfile.mkdtemp())
        store = PersistentMemoryStore(tmp / "metamemory.db")
        store.add_episode(MemoryEpisode(
            episode_id="ep_enc", tenant_id="t1", domain_id="d1", source_uri="u://enc",
            content="这是绝密原文：电话 13800138000", actor="alice",
            occurred_at="2026-09-27T10:00:00+08:00"))
        row = store.db.query(
            "SELECT content, content_encrypted, content_key_version, content_hash"
            " FROM memory_episodes WHERE episode_id='ep_enc'")[0]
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
