"""租户签名密钥（chg-013 R1，business/05 信任栈）：Ed25519 逐条签名——锚在流之前的兑现。

- 每租户一把签名私钥，KEK 包装落库（与 tenant_deks 同纪律：aad=tenant_id，rotate 同面）；
- 签名对象=episode 证据核（episode_id‖content_hash‖actor‖occurred_at）——签名证明
  "该记录由该租户密钥签发"，不证明"内容为真"（真实性由 S1–S4+NLI 表达，两套语义不混用）；
- 验证=重算核+公钥校验；密文不可见时（对象化路径）以 content_hash 为核，不触原文。
"""

from __future__ import annotations

import base64
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)


def _canonical_core(episode_id: str, content_hash: str, actor: str, occurred_at: str) -> bytes:
    return (
        json_dumps({"episode_id": episode_id, "content_hash": content_hash, "actor": actor, "occurred_at": occurred_at})
    ).encode("utf-8")


def json_dumps(value) -> str:
    import json

    return json.dumps(value, sort_keys=True, ensure_ascii=False)


class TenantSigningKeys:
    """签名钥存储：表 tenant_signing_keys（tenant_id PK, public_key, private_wrapped, key_version）。"""

    def __init__(self, db, keystore) -> None:
        self.db = db
        self.keystore = keystore  # 复用 KEK 体系（TenantKeyStore 的 KEK 解包装置）

    def _ensure(self, tenant_id: str) -> dict:
        rows = self.db.query("SELECT * FROM tenant_signing_keys WHERE tenant_id=?", (tenant_id,))
        if rows:
            return dict(rows[0])
        private = Ed25519PrivateKey.generate()
        private_bytes = private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        public_bytes = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        wrapped = self.keystore.wrap_raw(tenant_id, private_bytes)
        self.db.execute(
            "INSERT INTO tenant_signing_keys(tenant_id,public_key,private_wrapped,key_version) "
            "VALUES(?,?,?,1) ON CONFLICT(tenant_id) DO NOTHING",
            (tenant_id, base64.b64encode(public_bytes).decode(), wrapped),
        )
        return dict(self.db.query("SELECT * FROM tenant_signing_keys WHERE tenant_id=?", (tenant_id,))[0])

    def _private_key(self, tenant_id: str, row: dict) -> Ed25519PrivateKey:
        private_bytes = self.keystore.unwrap_raw(tenant_id, row["private_wrapped"])
        return Ed25519PrivateKey.from_private_bytes(private_bytes)

    def sign_episode(self, episode_id: str, tenant_id: str, content_hash: str, actor: str, occurred_at: str) -> dict:
        """签名并落 episode_signatures；返回 {signature, public_key}。"""
        row = self._ensure(tenant_id)
        core = _canonical_core(episode_id, content_hash, actor, occurred_at)
        signature = self._private_key(tenant_id, row).sign(core)
        self.db.execute(
            "INSERT INTO episode_signatures(episode_id,tenant_id,signature,public_key,signed_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(episode_id) DO UPDATE SET signature=excluded.signature, "
            "public_key=excluded.public_key, signed_at=excluded.signed_at",
            (episode_id, tenant_id, base64.b64encode(signature).decode(), row["public_key"], secrets.token_hex(8)),
        )
        return {"signature": base64.b64encode(signature).decode(), "public_key": row["public_key"]}

    def verify(self, episode_id: str, tenant_id: str, content_hash: str, actor: str, occurred_at: str) -> dict:
        """重算证据核+公钥验签；签名缺失=未签名（显式状态，非失败）。"""
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        rows = self.db.query(
            "SELECT signature, public_key FROM episode_signatures WHERE episode_id=? AND tenant_id=?",
            (episode_id, tenant_id),
        )
        if not rows:
            return {"episode_id": episode_id, "signed": False}
        core = _canonical_core(episode_id, content_hash, actor, occurred_at)
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(rows[0]["public_key"])).verify(
                base64.b64decode(rows[0]["signature"]), core
            )
            return {"episode_id": episode_id, "signed": True, "valid": True}
        except (InvalidSignature, ValueError):
            return {"episode_id": episode_id, "signed": True, "valid": False}
