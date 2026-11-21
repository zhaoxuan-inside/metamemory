"""DEK/KEK 两层密钥（_04 安全基线第 10 项：敏感字段 AES-GCM + key_version 轮转）。

- KEK（根密钥）：env METAMEMORY_KEK（hex 64 位）> 数据目录 var/keys/kek（首启自动生成，
  权限 0600）；KEK 不入库（密钥与数据分离——库泄露不等于明文泄露）。
- DEK（租户数据密钥）：每租户 32 字节随机，AES-GCM(KEK) 包装后落库（tenants.dek_wrapped）；
  轮转 = 生成新版本（tenant_deks 历史保留），旧密文读路径按版本解密、写路径用当前版
  ——惰性重加密（不迁移历史，新写覆盖）。
- 加密对象：原文层 memory_episodes.content（证据层全量保底的最敏感字段）。检索面
  （segments 全文索引）保持明文——FTS 的物理前提；检索索引与正文的边界在 README 档位边界节说明。
infra 技术动作（豁免五段签名）。
"""

from __future__ import annotations

import os
import secrets
import time
from pathlib import Path

from .crypto import AesGcm

_NOW = lambda: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())  # noqa: E731


def _load_or_create_kek(data_dir: Path) -> bytes:
    env_hex = os.environ.get("METAMEMORY_KEK")
    if env_hex:
        kek = bytes.fromhex(env_hex)
        if len(kek) != 32:
            raise ValueError("METAMEMORY_KEK 需为 64 位 hex（32 字节）")
        return kek
    key_dir = Path(data_dir) / "keys"
    key_dir.mkdir(parents=True, exist_ok=True)
    key_file = key_dir / "kek"
    import fcntl

    with key_file.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        encoded = handle.read().strip()
        if not encoded:
            encoded = secrets.token_bytes(32).hex()
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
            key_file.chmod(0o600)
        kek = bytes.fromhex(encoded)
        if len(kek) != 32:
            raise ValueError("KEK 文件必须包含 32 字节密钥")
        return kek


class TenantKeyStore:
    """租户 DEK 管理两层密钥：KEK 包装 DEK 落库，版本化轮转 + 惰性重加密。"""

    def __init__(self, db, data_dir: Path | str) -> None:
        self.db = db
        self._kek = _load_or_create_kek(Path(data_dir))

    def current_version(self, tenant_id: str) -> int:
        rows = self.db.query("SELECT dek_key_version FROM tenants WHERE id=?", (tenant_id,))
        return int(rows[0]["dek_key_version"]) if rows else 1

    def _ensure_tenant(self, tenant_id: str) -> None:
        self.db.execute(
            "INSERT INTO tenants(id, plan, created_at) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
            (tenant_id, "free", _NOW()),
        )

    def get(self, tenant_id: str, version: int | None = None) -> AesGcm:
        with self.db.transaction(lock_key="dek:" + tenant_id):
            return self._get(tenant_id, version)

    def _get(self, tenant_id: str, version: int | None = None) -> AesGcm:
        """取租户 DEK（unwrap）：指定版本读历史，缺省当前版。"""
        self._ensure_tenant(tenant_id)
        version = version if version is not None else self.current_version(tenant_id)
        if version == 1:
            rows = self.db.query("SELECT dek_wrapped FROM tenants WHERE id=?", (tenant_id,))
            if not rows or rows[0]["dek_wrapped"] is None:
                dek = secrets.token_bytes(32)  # 首启：生成租户 DEK
                nonce = secrets.token_bytes(12)
                wrapped = nonce + AesGcm(self._kek).encrypt(
                    nonce,
                    dek,  # 落库 = nonce ‖ ct‖tag
                    aad=tenant_id.encode(),
                )
                self.db.execute("UPDATE tenants SET dek_wrapped=?, dek_key_version=1 WHERE id=?", (wrapped, tenant_id))
                cipher = AesGcm(dek)
                return cipher
            wrapped = rows[0]["dek_wrapped"]
        else:
            rows = self.db.query(
                "SELECT wrapped FROM tenant_deks WHERE tenant_id=? AND version=?", (tenant_id, version)
            )
            if not rows:
                raise KeyError(f"租户 {tenant_id} 无 DEK 版本 {version}")
            wrapped = rows[0]["wrapped"]
        dek = AesGcm(self._kek).decrypt(
            wrapped[:12],
            wrapped[12:],  # wrapped = nonce ‖ ct‖tag
            aad=tenant_id.encode(),
        )
        cipher = AesGcm(dek)
        return cipher

    def wrap_raw(self, tenant_id: str, raw: bytes) -> str:
        """KEK 包装任意密钥材料（chg-013：签名私钥与 DEK 同纪律，aad=tenant_id+":sign"）。

        返回 base64 文本（PG 档 TEXT 列存取两端一致；SQLite 同样以文本落库）。
        """
        import base64

        nonce = secrets.token_bytes(12)
        wrapped = nonce + AesGcm(self._kek).encrypt(nonce, raw, aad=(tenant_id + ":sign").encode())
        return base64.b64encode(wrapped).decode()

    def unwrap_raw(self, tenant_id: str, wrapped) -> bytes:
        import base64

        if isinstance(wrapped, str):
            wrapped = base64.b64decode(wrapped)
        return AesGcm(self._kek).decrypt(wrapped[:12], wrapped[12:], aad=(tenant_id + ":sign").encode())

    def rotate(self, tenant_id: str) -> int:
        with self.db.transaction(lock_key="dek:" + tenant_id):
            return self._rotate(tenant_id)

    def _rotate(self, tenant_id: str) -> int:
        """轮转：新版本 DEK 入历史，写路径即用新版（旧密文惰性重加密）。"""
        self._ensure_tenant(tenant_id)
        current = self.current_version(tenant_id)
        new_version = current + 1
        dek = secrets.token_bytes(32)
        nonce = secrets.token_bytes(12)
        wrapped = nonce + AesGcm(self._kek).encrypt(nonce, dek, aad=tenant_id.encode())
        self.db.execute(
            (
                "INSERT INTO tenant_deks(tenant_id, version, wrapped, created_at) VALUES(?,?,?,?)"
                " ON CONFLICT(tenant_id,version) DO UPDATE SET wrapped=excluded.wrapped,created_a"
                "t=excluded.created_at"
            ),
            (tenant_id, new_version, wrapped, _NOW()),
        )
        self.db.execute("UPDATE tenants SET dek_key_version=? WHERE id=?", (new_version, tenant_id))
        return new_version
