"""授权三元组注册表（视野 × 目的 × 时效）：撤回幂等，到期惰性判定。"""

from __future__ import annotations

import time

from ..domain.models import AuthorizationRecord
from ..domain.store import MemoryStore


class AuthzRegistry:
    """授权记录的进程内承载（full 档由 authorization_records 表替换）。"""

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def grant(
        self,
        grantee: str,
        object_ref: str,
        level: str,
        purpose: str,
        allowed_purposes: list[str] | None = None,
        ttl_seconds: int | None = None,
        tenant_id: str = "",
        domain_id: str = "",
    ) -> AuthorizationRecord:
        record = AuthorizationRecord(
            auth_id=self.store.next_id("auth"),
            grantee=grantee,
            object_ref=object_ref,
            level=level,
            purpose=purpose,
            allowed_purposes=allowed_purposes or [purpose],
            expires_at=time.time() + ttl_seconds if ttl_seconds else None,
            tenant_id=tenant_id,
            domain_id=domain_id,
        )
        saved: AuthorizationRecord = self.store.save_authz(record)
        return saved

    def revoke(self, auth_id: str) -> bool:
        record = self.store.authz.get(auth_id)
        if record is None or record.status != "active":
            return False
        record.status = "revoked"  # 撤回幂等：停止未来检索
        self.store.save_authz(record)
        return True

    def active_for(
        self,
        grantee: str,
        object_ref: str,
        tenant_id: str = "",
        owner_tenant: str = "",
        purpose: str | None = None,
        owner_domain: str = "",
        grantee_domain: str = "",
    ) -> AuthorizationRecord | None:
        from metamemory_framework.stores.interfaces import json_each_values

        je_from, je_val = json_each_values(getattr(self.store.db, "dialect", "sqlite"), "allowed_purposes")
        rows = self.store.db.query(
            (
                "SELECT auth_id FROM authorization_records WHERE tenant_id=? AND domain_id=? AND (object_ref=? OR "
                "object_ref='*') AND (grantee=? OR (tenant_id=? AND grantee=?)) AND status='active' AND "
                f"(expires_at IS NULL OR expires_at>?) AND EXISTS (SELECT 1 FROM "
                f"{je_from} WHERE {je_val}=?) "
                "AND NOT EXISTS (SELECT 1 FROM social_authorizations s "
                "WHERE s.auth_id=authorization_records.auth_id AND s.recipient_domain!=?)"
            ),
            (
                owner_tenant,
                owner_domain,
                object_ref,
                f"{tenant_id}:{grantee}",
                tenant_id,
                grantee,
                time.time(),
                purpose,
                grantee_domain,
            ),
        )
        return self.store.authz[rows[0]["auth_id"]] if rows else None
