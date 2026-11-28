"""信任栈动作（chg-013 R2）：委托范围对象——代理人三件套的"委托域"一等实体。"""

from __future__ import annotations

import json
import re
import time

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")


def _audit(context, tenant, action, ref, detail):
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(tenant.actor, action, ref, tenant_id=tenant.tenant_id, detail=detail)


@unified_method("mandate.grant", 1, "orchestration")
@transactional
def mandate_grant(input, output, context, tenant, metrics, evolution) -> bool:
    """签发委托范围（human owner）：视野×用途×时效×can_commit×承诺额度。"""
    # 参数名避开 payload 保留字（call_protocol 过滤 credential_id 防身份注入）
    credential_id = input.get("target_credential")
    if not isinstance(credential_id, str) or not re.fullmatch(r"[a-f0-9]{64}", credential_id):
        evolution.fail("VALID_FAILED", "target_credential 须为被委托凭证的 key_hash")
        return False
    db = context.deps["store"].db
    rows = db.query(
        "SELECT c.owner_actor FROM api_keys k LEFT JOIN credential_owners c ON c.credential_id=k.key_hash "
        "WHERE k.key_hash=?",
        (credential_id,),
    )
    if not rows or (rows[0]["owner_actor"] or "") != tenant.actor:
        evolution.fail("VALID_FAILED", "NOT_FOUND: 凭证不在当前身份范围（owner 归属校验）")
        return False
    scope = input.get("scope") or {}
    if not isinstance(scope, dict):
        evolution.fail("VALID_FAILED", "scope 须为对象")
        return False
    can_commit = input.get("can_commit", False)
    budget = input.get("commit_budget", 0)
    if not isinstance(can_commit, bool) or not isinstance(budget, int) or budget < 0 or budget > 1000:
        evolution.fail("VALID_FAILED", "can_commit 须为布尔；commit_budget 须为 0..1000")
        return False
    expires_at = input.get("expires_at")
    if expires_at is not None and (not isinstance(expires_at, (int, float)) or expires_at <= time.time()):
        evolution.fail("VALID_FAILED", "expires_at 须为未来时间戳")
        return False
    import secrets

    mandate_id = "mdt_" + secrets.token_hex(16)
    now = time.time()
    with db.transaction(lock_key="mandate:" + tenant.actor):
        db.execute(
            "INSERT INTO delegation_mandates(mandate_id,tenant_id,credential_id,scope,can_commit,"
            "commit_budget,commit_used,expires_at,status,revision,created_by,created_at) "
            "VALUES(?,?,?,?,?,?,0,?,'active',1,?,?)",
            (
                mandate_id, tenant.tenant_id, credential_id,
                json.dumps(scope, ensure_ascii=False), int(can_commit), budget,
                expires_at, tenant.actor, now,
            ),
        )
    _audit(context, tenant, "mandate.grant", mandate_id,
           {"credential": credential_id[:16], "can_commit": can_commit, "budget": budget})
    output.update({"mandate_id": mandate_id, "can_commit": can_commit, "commit_budget": budget})
    return True


@unified_method("mandate.revoke", 1, "orchestration")
@transactional
def mandate_revoke(input, output, context, tenant, metrics, evolution) -> bool:
    """撤销委托（幂等）：承诺即刻停止，已生效承诺按 intents 撤回面另行处理。"""
    mandate_id = input.get("mandate_id")
    if not isinstance(mandate_id, str) or not mandate_id.startswith("mdt_"):
        evolution.fail("VALID_FAILED", "mandate_id 非法")
        return False
    db = context.deps["store"].db
    rows = db.query("SELECT mandate_id, status FROM delegation_mandates WHERE mandate_id=? AND tenant_id=?",
                    (mandate_id, tenant.tenant_id))
    if not rows:
        evolution.fail("VALID_FAILED", "NOT_FOUND: 委托不存在")
        return False
    with db.transaction(lock_key="mandate:" + mandate_id):
        db.execute(
            "UPDATE delegation_mandates SET status='revoked', revision=revision+1 WHERE mandate_id=?", (mandate_id,)
        )
    _audit(context, tenant, "mandate.revoke", mandate_id, {})
    output.update({"mandate_id": mandate_id, "status": "revoked"})
    return True


@unified_method("mandate.list", 1, "data")
def mandate_list(input, output, context, tenant, metrics, evolution) -> bool:
    db = context.deps["store"].db
    rows = db.query(
        "SELECT mandate_id, credential_id, scope, can_commit, commit_budget, commit_used, expires_at, status "
        "FROM delegation_mandates WHERE tenant_id=? ORDER BY created_at DESC LIMIT 100",
        (tenant.tenant_id,),
    )
    output.update({"mandates": [dict(r) for r in rows]})
    return True
