"""组织租户动作（chg-011 R1，ADR-010）：组织=多成员的租户；成员资格≠内容权限。

纪律沿 social 切片：状态机+revision CAS+审计同事务提交；重复邀请幂等返回同一行；
owner 不可被移除、不可自行退出（组织存续底线）；角色判权在 handler 内查 org_members。
"""

from __future__ import annotations

import json
import re
import time

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
_NAME = re.compile(r"[\w][\w\- ·&()（）]{1,63}\Z", re.UNICODE)


def _principal(tenant):
    return {
        "tenant_id": tenant.tenant_id,
        "domain_id": tenant.domain_id,
        "actor": tenant.actor,
    }


def _address(value):
    if not isinstance(value, dict) or any(
        not isinstance(value.get(k), str) or not _ID.fullmatch(value[k]) for k in ("tenant_id", "domain_id", "actor")
    ):
        raise ValueError("身份需要 tenant_id/domain_id/actor（字母数字点横线下划线）")
    return json.dumps({k: value[k] for k in ("tenant_id", "domain_id", "actor")}, sort_keys=True)


def _audit(context, tenant, action, object_ref, detail):
    context.deps["audit"].append(tenant.actor, action, object_ref, tenant_id=tenant.tenant_id, detail=detail)


def _org_role(context, org_tenant: str, actor: str) -> str | None:
    """调用者在指定组织的当前角色（未接受成员=None）。"""
    rows = context.deps["store"].db.query(
        "SELECT role FROM org_members WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
        (org_tenant, actor),
    )
    return rows[0]["role"] if rows else None


def _require_org_role(context, org_tenant: str, actor: str, allowed: tuple[str, ...], evolution) -> str | None:
    role = _org_role(context, org_tenant, actor)
    if role is None:
        evolution.fail("VALID_FAILED", "ORG-4030: 非本组织有效成员")
        return None
    if role not in allowed:
        evolution.fail("VALID_FAILED", f"ORG-4032: 需要 {'/'.join(allowed)} 角色")
        return None
    return role


def _publish_member_event(context, tenant, metrics, org_tenant: str, member_row, event_name: str) -> None:
    """成员事件发布（ADR-009 最小分发）：org 地址 + 成员地址；订阅方在同事务内落主体边。"""
    if member_row is None:
        return
    org = _org_row(context, org_tenant)
    kernel = context.deps.get("kernel")
    if org is None or kernel is None:
        return
    payload = {
        "org_id": org_tenant,
        "org_address": {"tenant_id": org["tenant_id"], "domain_id": org["org_domain"], "actor": org["org_actor"]},
        "member_address": {
            "tenant_id": member_row["personal_tenant_id"],
            "domain_id": member_row["personal_domain_id"],
            "actor": member_row["personal_actor"],
        },
    }
    kernel.publish_event(event_name, payload, context, tenant, metrics)


def _member_row(context, org_tenant: str, personal_actor: str):
    rows = context.deps["store"].db.query(
        "SELECT * FROM org_members WHERE tenant_id=? AND personal_actor=?", (org_tenant, personal_actor)
    )
    return dict(rows[0]) if rows else None


def _org_row(context, org_tenant: str):
    rows = context.deps["store"].db.query("SELECT * FROM orgs WHERE tenant_id=?", (org_tenant,))
    return dict(rows[0]) if rows else None


def _org_view(org, role=None):
    view = {
        "org_id": org["tenant_id"],
        "domain_id": org["org_domain"],
        "org_actor": org["org_actor"],
        "name": org["name"],
        "verification_state": org["verification_state"],
        "revision": org["revision"],
    }
    if role:
        view["my_role"] = role
    return view


@unified_method("org.create", 1, "orchestration")
@transactional
def org_create(input, output, context, tenant, metrics, evolution) -> bool:
    """创建组织：铸 t_/d_/u_ 三元组 + orgs 注册行 + 创建者 owner 成员行（同事务）。"""
    name = input.get("name")
    if not isinstance(name, str) or not _NAME.fullmatch(name.strip()):
        evolution.fail("VALID_FAILED", "组织名须为 2-64 位可见字符（字母数字中文空格·-·&()）")
        return False
    canonical = name.strip().lower()
    db = context.deps["store"].db
    if db.query("SELECT 1 FROM orgs WHERE name_canonical=?", (canonical,)):
        evolution.fail("VALID_FAILED", "ORG-4090: 组织名已被使用")
        return False
    import secrets

    org_tenant, org_domain, org_actor = (
        prefix + secrets.token_hex(16) for prefix in ("t_", "d_", "u_")
    )
    now = time.time()
    me = _principal(tenant)
    with db.transaction(lock_key="org-create:" + canonical):
        db.execute(
            "INSERT INTO tenants(id, plan, created_at) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
            (org_tenant, "free", now),
        )
        db.execute(
            "INSERT INTO orgs(tenant_id,org_domain,org_actor,name,name_canonical,verification_state,"
            "revision,created_by,created_at) VALUES(?,?,?,?,?,'unverified',1,?,?)",
            (org_tenant, org_domain, org_actor, name.strip(), canonical, tenant.actor, now),
        )
        db.execute(
            "INSERT INTO org_members(tenant_id,personal_tenant_id,personal_domain_id,personal_actor,"
            "role,state,revision,invited_by,invited_at) VALUES(?,?,?,?,'owner','accepted',1,?,?)",
            (org_tenant, me["tenant_id"], me["domain_id"], me["actor"], me["actor"], now),
        )
    _audit(context, tenant, "org.create", org_tenant, {"name": name.strip(), "canonical": canonical})
    output.update(_org_view(_org_row(context, org_tenant) or {}, role="owner"))
    return True


@unified_method("org.invite", 1, "orchestration")
@transactional
def org_invite(input, output, context, tenant, metrics, evolution) -> bool:
    """邀请成员（owner/admin）：pending 行幂等；重复邀请返回同一记录不自动接受。"""
    org_tenant = input.get("org_id")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant):
        evolution.fail("VALID_FAILED", "org_id 非法")
        return False
    role = _require_org_role(context, org_tenant, tenant.actor, ("owner", "admin"), evolution)
    if role is None:
        return False
    try:
        target = _address(input.get("target"))
    except ValueError as exc:
        evolution.fail("VALID_FAILED", str(exc))
        return False
    if _org_role(context, org_tenant, json.loads(target)["actor"]) is not None:
        evolution.fail("VALID_FAILED", "对方已是本组织有效成员")
        return False
    invite_role = input.get("role", "member")  # chg-020：可选 member|admin（owner 不可邀请为 owner，所有权只能移交）
    if invite_role not in ("member", "admin"):
        evolution.fail("VALID_FAILED", "role 仅支持 member|admin")
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="org:" + org_tenant):
        existing = _member_row(context, org_tenant, json.loads(target)["actor"])
        if existing is None:
            now = time.time()
            db.execute(
                "INSERT INTO org_members(tenant_id,personal_tenant_id,personal_domain_id,personal_actor,"
                "role,state,revision,invited_by,invited_at) VALUES(?,?,?,?,?,'pending',1,?,?)",
                (
                    org_tenant,
                    json.loads(target)["tenant_id"],
                    json.loads(target)["domain_id"],
                    json.loads(target)["actor"],
                    invite_role,
                    tenant.actor,
                    now,
                ),
            )
            _audit(context, tenant, "org.invite", org_tenant, {"target": json.loads(target), "role": invite_role})
            existing = _member_row(context, org_tenant, json.loads(target)["actor"])
        output.update({"member": {**existing, "org": _org_view(_org_row(context, org_tenant) or {})}})
    return True


@unified_method("org.respond", 1, "orchestration")
@transactional
def org_respond(input, output, context, tenant, metrics, evolution) -> bool:
    """受邀人响应：accept→accepted（仅受邀人）；decline→declined。幂等到目标态。"""
    org_tenant = input.get("org_id")
    decision = input.get("decision")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant) or decision not in ("accept", "decline"):
        evolution.fail("VALID_FAILED", "org_id/decision 非法")
        return False
    row = _member_row(context, org_tenant, tenant.actor)
    if row is None or row["state"] != "pending":
        evolution.fail("VALID_FAILED", "ORG-4040: 无待响应的本组织邀请")
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="org:" + org_tenant):
        target_state = "accepted" if decision == "accept" else "declined"
        if row["state"] != target_state:
            db.execute(
                "UPDATE org_members SET state=?, revision=revision+1 WHERE tenant_id=? AND personal_actor=?",
                (target_state, org_tenant, tenant.actor),
            )
            _audit(context, tenant, "org." + decision, org_tenant, {"role": row["role"]})
        row = _member_row(context, org_tenant, tenant.actor)
        if target_state == "accepted":
            _publish_member_event(context, tenant, metrics, org_tenant, row, "org.member.accepted")
    output.update({"member": row})
    return True


@unified_method("org.leave", 1, "orchestration")
@transactional
def org_leave(input, output, context, tenant, metrics, evolution) -> bool:
    """成员退出（owner 不可退出——组织存续底线；owner 转移另立移交动作）。"""
    org_tenant = input.get("org_id")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant):
        evolution.fail("VALID_FAILED", "org_id 非法")
        return False
    role = _org_role(context, org_tenant, tenant.actor)
    if role is None:
        evolution.fail("VALID_FAILED", "ORG-4030: 非本组织有效成员")
        return False
    if role == "owner":
        evolution.fail("VALID_FAILED", "ORG-4033: owner 不可退出组织（先移交所有权，移交另立）")
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="org:" + org_tenant):
        db.execute(
            "UPDATE org_members SET state='left', revision=revision+1, closed_at=? "
            "WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
            (time.time(), org_tenant, tenant.actor),
        )
        _audit(context, tenant, "org.leave", org_tenant, {"role": role})
        _publish_member_event(
            context, tenant, metrics, org_tenant, _member_row(context, org_tenant, tenant.actor), "org.member.left"
        )
    output.update({"state": "left"})
    return True


@unified_method("org.remove", 1, "orchestration")
@transactional
def org_remove(input, output, context, tenant, metrics, evolution) -> bool:
    """移除成员（owner/admin）：owner 不可被移除；移除后成员资格终止。"""
    org_tenant = input.get("org_id")
    target_actor = input.get("target_actor")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant) or not isinstance(target_actor, str):
        evolution.fail("VALID_FAILED", "org_id/target_actor 非法")
        return False
    role = _require_org_role(context, org_tenant, tenant.actor, ("owner", "admin"), evolution)
    if role is None:
        return False
    target = _member_row(context, org_tenant, target_actor)
    if target is None or target["state"] not in ("pending", "accepted"):
        evolution.fail("VALID_FAILED", "ORG-4040: 目标不是在册成员")
        return False
    if target["role"] == "owner":
        evolution.fail("VALID_FAILED", "ORG-4033: owner 不可被移除")
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="org:" + org_tenant):
        db.execute(
            "UPDATE org_members SET state='removed', revision=revision+1, closed_at=? "
            "WHERE tenant_id=? AND personal_actor=?",
            (time.time(), org_tenant, target_actor),
        )
        _audit(context, tenant, "org.remove", org_tenant, {"target": target_actor, "by": role})
        _publish_member_event(context, tenant, metrics, org_tenant, _member_row(context, org_tenant, target_actor),
                              "org.member.removed")
    output.update({"state": "removed", "target_actor": target_actor})
    return True


@unified_method("org.list", 1, "data")
def org_list(input, output, context, tenant, metrics, evolution) -> bool:
    """我的组织：按个人身份列出全部成员关系（含 pending/left 历史）。"""
    rows = context.deps["store"].db.query(
        "SELECT m.role, m.state, m.revision, m.invited_at, o.tenant_id AS org_id, o.org_domain, "
        "o.org_actor, o.name, o.verification_state FROM org_members m JOIN orgs o ON o.tenant_id=m.tenant_id "
        "WHERE m.personal_tenant_id=? AND m.personal_actor=? ORDER BY m.invited_at DESC LIMIT 100",
        (tenant.tenant_id, tenant.actor),
    )
    output.update({"memberships": [dict(r) for r in rows]})
    return True


@unified_method("org.members", 1, "data")
def org_members(input, output, context, tenant, metrics, evolution) -> bool:
    """成员列表：任意有效成员可读（在册成员视图；pending 仅 owner/admin 可见全量）。"""
    org_tenant = input.get("org_id")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant):
        evolution.fail("VALID_FAILED", "org_id 非法")
        return False
    role = _org_role(context, org_tenant, tenant.actor)
    if role is None:
        evolution.fail("VALID_FAILED", "ORG-4030: 非本组织有效成员")
        return False
    rows = context.deps["store"].db.query(
        "SELECT personal_actor, role, state, revision, invited_at FROM org_members "
        "WHERE tenant_id=? AND (? IN ('owner','admin') OR state='accepted') ORDER BY invited_at",
        (org_tenant, role),
    )
    output.update({"members": [dict(r) for r in rows], "my_role": role})
    return True


@unified_method("org.agent_create", 1, "orchestration")
@transactional
def org_agent_create(input, output, context, tenant, metrics, evolution) -> bool:
    """组织 Agent 凭证签发（owner/admin，R2）：agent key 挂组织租户；明文仅展示一次。"""
    org_tenant = input.get("org_id")
    note = input.get("note") or ""
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant):
        evolution.fail("VALID_FAILED", "org_id 非法")
        return False
    role = _require_org_role(context, org_tenant, tenant.actor, ("owner", "admin"), evolution)
    if role is None:
        return False
    org = _org_row(context, org_tenant)
    if org is None:
        evolution.fail("VALID_FAILED", "ORG-4040: 组织不存在")
        return False
    keys = context.deps.get("keys")
    if keys is None:
        evolution.fail("VALID_FAILED", "keys 服务不可用")
        return False
    import secrets as _secrets

    agent_actor = "u_" + _secrets.token_hex(16)
    key = keys.create(
        org_tenant, org["org_domain"], agent_actor,
        role="agent", owner_actor=org["org_actor"], credential_kind="api", entropy_bytes=32,
    )
    _audit(context, tenant, "org.agent_create", org_tenant,
           {"agent_actor": agent_actor, "note": str(note)[:200]})
    output.update({"agent_actor": agent_actor, "key": key})
    return True


@unified_method("org.transfer_ownership", 1, "orchestration")
@transactional
def org_transfer_ownership(input, output, context, tenant, metrics, evolution) -> bool:
    """所有权移交（仅 owner）：目标须为 accepted admin → 原.owner→admin、目标.admin→owner。"""
    org_tenant = input.get("org_id")
    target_actor = input.get("target_actor")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant) or not isinstance(target_actor, str):
        evolution.fail("VALID_FAILED", "org_id/target_actor 非法")
        return False
    role = _require_org_role(context, org_tenant, tenant.actor, ("owner",), evolution)
    if role is None:
        return False
    if target_actor == tenant.actor:
        evolution.fail("VALID_FAILED", "ORG-4034: 不可移交给自己")
        return False
    target = _member_row(context, org_tenant, target_actor)
    if target is None or target["state"] != "accepted" or target["role"] != "admin":
        evolution.fail("VALID_FAILED", "ORG-4035: 目标须为 accepted 状态的 admin 成员")
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="org:" + org_tenant):
        db.execute(
            "UPDATE org_members SET role='admin', revision=revision+1 WHERE tenant_id=? AND personal_actor=?",
            (org_tenant, tenant.actor),
        )
        db.execute(
            "UPDATE org_members SET role='owner', revision=revision+1 WHERE tenant_id=? AND personal_actor=?",
            (org_tenant, target_actor),
        )
    _audit(context, tenant, "org.transfer_ownership", org_tenant,
           {"from": tenant.actor, "to": target_actor})
    output.update({"transferred": True, "new_owner": target_actor})
    return True


@unified_method("org.verify_submit", 1, "orchestration")
@transactional
def org_verify_submit(input, output, context, tenant, metrics, evolution) -> bool:
    """企业核验提交（owner，R2）：unverified/rejected → pending；材料以记忆条目引用锚定。"""
    org_tenant = input.get("org_id")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant):
        evolution.fail("VALID_FAILED", "org_id 非法")
        return False
    if _require_org_role(context, org_tenant, tenant.actor, ("owner",), evolution) is None:
        return False
    org = _org_row(context, org_tenant)
    if org is None:
        evolution.fail("VALID_FAILED", "ORG-4040: 组织不存在")
        return False
    if org["verification_state"] in ("pending", "verified"):
        evolution.fail("VALID_FAILED", f"ORG-4091: 当前状态 {org['verification_state']} 不可重复提交")
        return False
    materials = input.get("material_refs")
    if materials is not None and (
        not isinstance(materials, list)
        or len(materials) > 16
        or any(not isinstance(m, str) or not _ID.fullmatch(m) for m in materials)
    ):
        evolution.fail("VALID_FAILED", "material_refs 须为 ≤16 个记忆条目 id 数组（材料以条目锚定）")
        return False
    db = context.deps["store"].db
    now = time.time()
    import secrets

    verification_id = "ver_" + secrets.token_hex(16)
    with db.transaction(lock_key="org:" + org_tenant):
        db.execute(
            "INSERT INTO org_verifications(verification_id,tenant_id,method,material_refs,applicant,"
            "state,note,submitted_at) VALUES(?,?,'manual',?,?,'pending',?,?)",
            (verification_id, org_tenant, json.dumps(materials or [], ensure_ascii=False), tenant.actor,
             str(input.get("note") or "")[:500], now),
        )
        db.execute(
            "UPDATE orgs SET verification_state='pending', revision=revision+1 WHERE tenant_id=? AND revision=?",
            (org_tenant, org["revision"]),
        )
    _audit(context, tenant, "org.verification.submit", org_tenant, {"verification_id": verification_id})
    output.update({"verification_id": verification_id, "verification_state": "pending"})
    return True


@unified_method("org.verify_review", 1, "orchestration")
@transactional
def org_verify_review(input, output, context, tenant, metrics, evolution) -> bool:
    """核验裁定（平台 operator，本地人工核验档）：pending → verified/rejected；年度到期由 sweep。"""
    keys = context.deps.get("keys")
    credential_id = (context.session or {}).get("credential_id") if context.session else None
    if keys is None or not credential_id or not keys.is_operator(credential_id):
        evolution.fail("AUTH-4030", "ORG-4035: 需要平台运维凭证")
        return False
    org_tenant = input.get("org_id")
    decision = input.get("decision")
    if not isinstance(org_tenant, str) or not _ID.fullmatch(org_tenant) or decision not in ("verified", "rejected"):
        evolution.fail("VALID_FAILED", "org_id/decision 非法")
        return False
    db = context.deps["store"].db
    org = _org_row(context, org_tenant)
    if org is None or org["verification_state"] != "pending":
        evolution.fail("VALID_FAILED", "ORG-4040: 无待裁定的核验申请")
        return False
    current = db.query(
        "SELECT verification_id, state FROM org_verifications WHERE tenant_id=? AND state='pending' "
        "ORDER BY submitted_at DESC LIMIT 1",
        (org_tenant,),
    )
    if not current:
        evolution.fail("VALID_FAILED", "ORG-4040: 无待裁定的核验申请")
        return False
    now = time.time()
    days = input.get("days")
    expires = now + (int(days) * 86400 if isinstance(days, int) and 1 <= days <= 3650 else 365 * 86400)
    with db.transaction(lock_key="org:" + org_tenant):
        db.execute(
            "UPDATE org_verifications SET state=?, reviewer=?, decided_at=?, expires_at=?, note=? "
            "WHERE verification_id=?",
            (decision, tenant.actor, now, expires if decision == "verified" else None,
             str(input.get("note") or "")[:500], current[0]["verification_id"]),
        )
        db.execute(
            "UPDATE orgs SET verification_state=?, revision=revision+1 WHERE tenant_id=?",
            (decision, org_tenant),
        )
    _audit(context, tenant, "org.verification.review", org_tenant,
           {"decision": decision, "verification_id": current[0]["verification_id"]})
    output.update({"org_id": org_tenant, "verification_state": decision, "expires_at": expires})
    return True


@unified_method("org.verify_sweep", 1, "data")
def org_verify_sweep(input, output, context, tenant, metrics, evolution) -> bool:
    """核验到期回收（sweep 调用）：verified 过期 → unverified（年度复验纪律）。"""
    now = time.time()
    db = context.deps["store"].db
    expired = db.query(
        "SELECT o.tenant_id, o.revision FROM orgs o JOIN org_verifications v ON v.tenant_id=o.tenant_id "
        "WHERE o.verification_state='verified' AND v.state='verified' AND v.expires_at IS NOT NULL "
        "AND v.expires_at<?",
        (now,),
    )
    changed = 0
    with db.transaction(lock_key="org-verify-sweep"):
        for row in expired:
            db.execute(
                "UPDATE orgs SET verification_state='unverified', revision=revision+1 WHERE tenant_id=? AND revision=?",
                (row["tenant_id"], row["revision"]),
            )
            changed += 1
    output.update({"expired": changed})
    return True
