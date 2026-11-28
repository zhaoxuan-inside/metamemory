"""API Key 存储（_06 §1 认证面）：key 即查询者——key 的登记信息直接派生 TenantCtx。

存储只落 sha256(key)，明文仅创建时返回一次。所有状态下都要求认证；
首次启动通过本机 CLI 创建凭证。
infra 技术动作（豁免五段）。
"""

from __future__ import annotations

import hashlib
import secrets
import time


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class ApiKeyStore:
    """API Key 注册表（SQLite api_keys；full 档由网关 APISIX 承载，接口同构）。"""

    def __init__(self, db) -> None:
        self.db = db
        from ..resources import asset_path

        self.db.ensure_schema(asset_path("schemas/sqlite_auth_tables.sql"))

    def create(
        self,
        tenant_id: str,
        domain_id: str,
        actor: str,
        note: str = "",
        role: str = "admin",
        visibility_ceiling: str = "L5",
        owner_actor: str | None = None,
        principal_kind: str | None = None,
        credential_kind: str = "api",
        entropy_bytes: int = 32,
    ) -> str:
        if not all(isinstance(value, str) and value.strip() for value in (tenant_id, domain_id, actor)):
            raise ValueError("租户、域和 actor 必须是非空字符串")
        if ":" in tenant_id:
            raise ValueError("tenant_id 不允许包含授权分隔符冒号")
        if role not in ("admin", "agent", "reader") or visibility_ceiling not in ("L1", "L2", "L3", "L3D", "L4", "L5"):
            raise ValueError("非法角色或可见性上限")
        if (
            credential_kind not in ("api", "browser", "task")
            or type(entropy_bytes) is not int
            or not 32 <= entropy_bytes <= 64
        ):
            raise ValueError("Invalid trusted credential type or entropy")
        if credential_kind != "api" and (role != "admin" or principal_kind not in (None, "human")):
            raise ValueError("Private credentials must belong to their human owner")
        principal_kind = principal_kind or ("agent" if role == "agent" else "human")
        owner_actor = owner_actor or actor
        if principal_kind not in ("human", "agent") or not isinstance(owner_actor, str) or not owner_actor.strip():
            raise ValueError("A valid credential owner and principal kind are required")
        if (role == "agent") != (principal_kind == "agent") or (principal_kind == "human" and owner_actor != actor):
            raise ValueError("Human credentials identify their owner; delegated agents require agent role")
        with self.db.transaction():
            key_hash: str = self._create(
                tenant_id,
                domain_id,
                actor,
                note,
                role,
                visibility_ceiling,
                owner_actor,
                principal_kind,
                credential_kind,
                entropy_bytes,
            )
            return key_hash

    def _create(
        self,
        tenant_id,
        domain_id,
        actor,
        note,
        role,
        visibility_ceiling,
        owner_actor,
        principal_kind,
        credential_kind,
        entropy_bytes,
    ):
        key = f"mm_{secrets.token_hex(entropy_bytes)}"
        self.db.execute(
            (
                "INSERT INTO api_keys(key_hash, tenant_id, domain_id, actor, role, visibility_ceiling, "
                "note, created_at) VALUES(?,?,?,?,?,?,?,?)"
            ),
            (
                _hash(key),
                tenant_id,
                domain_id,
                actor,
                role,
                visibility_ceiling,
                note,
                time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            ),
        )
        self.db.execute(
            "INSERT INTO tenants(id, plan, created_at) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
            (tenant_id, "free", time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())),
        )
        self.db.execute(
            "INSERT INTO credential_owners(credential_id,owner_actor,principal_kind) VALUES(?,?,?)",
            (_hash(key), owner_actor, principal_kind),
        )
        self.db.execute("INSERT INTO credential_types(credential_id,kind) VALUES(?,?)", (_hash(key), credential_kind))
        return key  # 明文仅此一次

    def authenticate(self, key: str) -> dict | None:
        return self.identity_by_id(_hash(key), purpose="api")

    def identity_by_id(self, credential_id: str, purpose="api") -> dict | None:
        if purpose not in ("api", "browser", "task"):
            raise ValueError("Invalid credential purpose")
        from .credential_policy import credential_live_sql

        live, args = credential_live_sql("k", allow_task=purpose == "task")
        rows = self.db.query(
            "SELECT k.tenant_id,k.domain_id,k.actor,k.role,k.visibility_ceiling,k.key_hash AS credential_id,"
            "c.owner_actor,c.principal_kind,COALESCE(kind.kind,'api') AS credential_kind,"
            "account.account_id,account.password_version FROM api_keys k LEFT JOIN credential_owners c "
            "ON c.credential_id=k.key_hash LEFT JOIN credential_types kind ON kind.credential_id=k.key_hash "
            "LEFT JOIN accounts account ON account.tenant_id=k.tenant_id AND account.domain_id=k.domain_id "
            "AND account.owner_actor=COALESCE(c.owner_actor,k.actor) "
            f"WHERE k.key_hash=? AND COALESCE(kind.kind,'api')=? AND {live}",
            (credential_id, purpose, *args),
        )
        if not rows:
            return None
        result = dict(rows[0])
        if result["principal_kind"] is None:
            result["principal_kind"] = "agent" if result["role"] == "agent" else "human"
            result["owner_actor"] = None if result["role"] == "agent" else result["actor"]
        return result

    def grant_operator(self, key_id):
        identity = self.identity_by_id(key_id)
        if not identity or identity["role"] != "admin" or identity["principal_kind"] != "human":
            raise ValueError("Only an active human API credential may be an operator")
        self.db.execute(
            "INSERT INTO platform_operators(credential_id) VALUES(?) ON CONFLICT(credential_id) DO NOTHING", (key_id,)
        )

    def is_operator(self, key_id):
        identity = self.identity_by_id(key_id)
        return bool(
            identity
            and identity["role"] == "admin"
            and identity["principal_kind"] == "human"
            and self.db.query("SELECT 1 FROM platform_operators WHERE credential_id=?", (key_id,))
        )

    def count(self) -> int:
        rows = self.db.query("SELECT COUNT(*) AS n FROM api_keys")
        return int(rows[0]["n"])

    def require_identity(self, key: str | None) -> dict:
        """key 即查询者；缺少 key 或 key 无效均拒绝。"""
        if key:
            record = self.authenticate(key)
            if record is None:
                raise PermissionError("AUTH-4010: 无效 API Key")
            return record
        raise PermissionError("AUTH-4010: 缺少 API Key；首次启动请使用 --create-key 在本机创建管理员凭证")

    def list_keys(self, tenant_id, domain_id, owner_actor=None):
        if not owner_actor:
            return []
        return [
            dict(row)
            for row in self.db.query(
                "SELECT k.key_hash AS key_id,k.actor,k.role,k.visibility_ceiling,k.note,k.created_at,"
                "c.owner_actor,c.principal_kind FROM api_keys k LEFT JOIN credential_owners c "
                "ON c.credential_id=k.key_hash WHERE k.tenant_id=? AND k.domain_id=? "
                "AND (c.owner_actor=? OR (c.credential_id IS NULL AND k.role!='agent' AND k.actor=?)) "
                "AND NOT EXISTS (SELECT 1 FROM credential_types kind WHERE "
                "kind.credential_id=k.key_hash AND kind.kind!='api') "
                "ORDER BY k.created_at",
                (tenant_id, domain_id, owner_actor, owner_actor),
            )
        ]

    def revoke(self, key_id, tenant_id, domain_id, owner_actor=None):
        if not owner_actor:
            return False
        return bool(
            self.db.execute(
                "DELETE FROM api_keys WHERE key_hash=? AND tenant_id=? AND domain_id=? AND "
                "NOT EXISTS(SELECT 1 FROM credential_types kind WHERE "
                "kind.credential_id=api_keys.key_hash AND kind.kind!='api') AND "
                "(EXISTS(SELECT 1 FROM credential_owners c "
                "WHERE c.credential_id=api_keys.key_hash AND c.owner_actor=?) "
                "OR (role!='agent' AND actor=? AND NOT EXISTS(SELECT 1 FROM credential_owners c "
                "WHERE c.credential_id=api_keys.key_hash)))",
                (key_id, tenant_id, domain_id, owner_actor, owner_actor),
            ).rowcount
        )
