"""Authenticated contacts and purpose-limited sharing of self-declared intents.

Relationships never imply permission. All mutations and audit events commit together.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")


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
        raise ValueError("Identity requires tenant_id/domain_id/actor using letters, digits, dot, dash or underscore")
    return json.dumps({k: value[k] for k in ("tenant_id", "domain_id", "actor")}, sort_keys=True)


def _audit(context, tenant, action, object_ref, detail):
    context.deps["audit"].append(tenant.actor, action, object_ref, tenant_id=tenant.tenant_id, detail=detail)


def _relationship(context, relationship_id, address):
    rows = context.deps["store"].db.query(
        "SELECT * FROM social_relationships WHERE relationship_id=? AND (party_a=? OR party_b=?)",
        (relationship_id, address, address),
    )
    return dict(rows[0]) if rows else None


def _result(row):
    return {
        **row,
        "party_a": json.loads(row["party_a"]),
        "party_b": json.loads(row["party_b"]),
        "inviter": json.loads(row["inviter"]),
    }


def _address_or_fail(tenant, evolution):
    try:
        return _address(_principal(tenant))
    except ValueError as exc:
        evolution.fail("VALID_FAILED", str(exc))
        return None


@unified_method("social.invite", 1, "orchestration")
@transactional
def social_invite(input, output, context, tenant, metrics, evolution) -> bool:
    me = _address_or_fail(tenant, evolution)
    if me is None:
        return False
    try:
        other = _address(input.get("target"))
    except ValueError as exc:
        evolution.fail("VALID_FAILED", str(exc))
        return False
    if me == other:
        evolution.fail("VALID_FAILED", "Cannot invite the same authenticated identity")
        return False
    a, b = sorted((me, other))
    rid = "rel_" + hashlib.sha256(json.dumps([a, b]).encode()).hexdigest()[:40]
    db = context.deps["store"].db
    with db.transaction(lock_key="social:" + rid):
        row = _relationship(context, rid, me)
        if row is None:
            now = time.time()
            db.execute(
                "INSERT INTO social_relationships VALUES(?,?,?,?,?,?,?,?)",
                (rid, a, b, me, "pending", 1, now, now),
            )
            _audit(context, tenant, "social.invite", rid, {"target": json.loads(other)})
            row = _relationship(context, rid, me)
        output.update(_result(row))
    return True


@unified_method("social.list", 1, "data")
def social_list(input, output, context, tenant, metrics, evolution) -> bool:
    me = _address_or_fail(tenant, evolution)
    if me is None:
        return False
    limit, after = input.get("limit", 50), input.get("after", "")
    if type(limit) is not int or not 1 <= limit <= 100 or not isinstance(after, str) or len(after) > 128:
        evolution.fail("VALID_FAILED", "limit must be 1..100; after must be a bounded string")
        return False
    rows = context.deps["store"].db.query(
        "SELECT * FROM social_relationships WHERE (party_a=? OR party_b=?) "
        "AND relationship_id>? ORDER BY relationship_id LIMIT ?",
        (me, me, after, limit + 1),
    )
    items = [_result(dict(row)) for row in rows[:limit]]
    output.update(
        items=items,
        next_cursor=items[-1]["relationship_id"] if len(rows) > limit else None,
    )
    return True


@unified_method("social.respond", 1, "orchestration")
@transactional
def social_respond(input, output, context, tenant, metrics, evolution) -> bool:
    me = _address_or_fail(tenant, evolution)
    if me is None:
        return False
    rid, decision = input.get("relationship_id", ""), input.get("decision")
    if not isinstance(rid, str) or len(rid) > 128 or decision not in ("accept", "revoke"):
        evolution.fail(
            "VALID_FAILED",
            "decision must be accept or revoke with a valid relationship_id",
        )
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="social:" + rid):
        row = _relationship(context, rid, me)
        if row is None:
            evolution.fail("NOT_FOUND", "Relationship not found")
            return False
        if decision == "accept" and (row["inviter"] == me or row["state"] == "revoked"):
            evolution.fail(
                "VALID_FAILED",
                "Only the invited identity may accept an unrevoked invitation",
            )
            return False
        state = "accepted" if decision == "accept" else "revoked"
        if row["state"] != state:
            if state == "revoked":
                # Only this relationship's grants: independent grants remain untouched.
                db.execute(
                    "UPDATE authorization_records SET status='revoked' WHERE auth_id IN "
                    "(SELECT auth_id FROM social_authorizations WHERE relationship_id=?)",
                    (rid,),
                )
            db.execute(
                "UPDATE social_relationships SET state=?,version=version+1,updated_at=? WHERE relationship_id=?",
                (state, time.time(), rid),
            )
            _audit(context, tenant, "social." + decision, rid, {"state": state})
        output.update(_result(_relationship(context, rid, me)))
    return True


@unified_method("social.share", 1, "orchestration")
@transactional
def social_share(input, output, context, tenant, metrics, evolution) -> bool:
    evolution.fail("VALID_FAILED", "Direct private-memory sharing has been replaced by user-enabled profiles")
    return False


@unified_method("social.withdraw", 1, "orchestration")
@transactional
def social_withdraw(input, output, context, tenant, metrics, evolution) -> bool:
    me = _address_or_fail(tenant, evolution)
    if me is None:
        return False
    rid, mid = input.get("relationship_id", ""), input.get("memory_id", "")
    if not isinstance(rid, str) or not isinstance(mid, str) or len(rid) > 128 or len(mid) > 128:
        evolution.fail(
            "VALID_FAILED",
            "Relationship and memory identifiers must be bounded strings",
        )
        return False
    db = context.deps["store"].db
    with db.transaction(lock_key="social:" + rid):
        if _relationship(context, rid, me) is None:
            evolution.fail("NOT_FOUND", "Relationship not found")
            return False
        db.execute(
            "UPDATE authorization_records SET status='revoked' WHERE auth_id IN "
            "(SELECT auth_id FROM social_authorizations WHERE relationship_id=? AND entry_id=? AND issuer=?)",
            (rid, mid, me),
        )
        _audit(context, tenant, "social.withdraw", mid, {"relationship_id": rid})
        output.update(relationship_id=rid, memory_id=mid, status="withdrawn")
    return True


@unified_method("social.intents", 1, "data")
def social_intents(input, output, context, tenant, metrics, evolution) -> bool:
    me = _address_or_fail(tenant, evolution)
    if me is None:
        return False
    limit, after = input.get("limit", 50), input.get("after", "")
    levels = ("L1", "L2", "L3", "L3D", "L4", "L5")
    ceiling = context.session.get("visibility_ceiling", "L1")
    if (
        type(limit) is not int
        or not 1 <= limit <= 100
        or not isinstance(after, str)
        or len(after) > 128
        or ceiling not in levels
    ):
        evolution.fail("VALID_FAILED", "Invalid pagination or visibility ceiling")
        return False
    allowed = levels[: levels.index(ceiling) + 1]
    store = context.deps["store"]
    rows = store.db.query(
        "SELECT e.entry_id FROM memory_entries e JOIN intent_details i ON i.entry_id=e.entry_id "
        "WHERE e.tenant_id=? AND e.domain_id=? AND e.subject=? AND e.entry_type='intent' "
        "AND e.gray_forgotten=0 AND e.stale=0 AND e.entry_id>? AND e.visibility IN ("
        + ",".join("?" for _ in allowed)
        + ") ORDER BY e.entry_id LIMIT ?",
        (tenant.tenant_id, tenant.domain_id, tenant.actor, after, *allowed, limit + 1),
    )
    items = []
    for row in rows[:limit]:
        entry, intent = (
            store.entries.get(row["entry_id"]),
            store.get_intent(row["entry_id"]),
        )
        from .access import may_read

        if entry is None or intent is None or not may_read(context, tenant, entry.entry_id, "search", "self"):
            continue
        state = intent.state
        try:
            if state == "active" and datetime.fromisoformat(intent.ttl_expires_at).timestamp() <= time.time():
                state = "expired"
        except (ValueError, TypeError):
            state = "expired"
        active_shares = store.db.query(
            "SELECT s.relationship_id,s.purpose,a.expires_at FROM social_authorizations s "
            "JOIN authorization_records a ON a.auth_id=s.auth_id "
            "JOIN social_relationships r ON r.relationship_id=s.relationship_id "
            "WHERE s.entry_id=? AND s.issuer=? AND a.status='active' AND a.expires_at>? "
            "AND r.state='accepted' ORDER BY s.relationship_id,s.purpose",
            (entry.entry_id, me, time.time()),
        )
        items.append(
            {
                "memory_id": entry.entry_id,
                "content": entry.object_value,
                "state": state,
                "origin": intent.origin,
                "visibility": entry.visibility,
                "expires_at": intent.ttl_expires_at,
                "shares": [dict(share) for share in active_shares],
                "source": {
                    "kind": "self-declaration",
                    "actor": entry.subject,
                    "created_at": entry.valid_from,
                },
            }
        )
    output.update(
        items=items,
        next_cursor=items[-1]["memory_id"] if len(rows) > limit and items else None,
    )
    return True
