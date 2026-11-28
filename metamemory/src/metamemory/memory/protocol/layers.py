"""Owner-managed classification, explicit sensitive permissions and platform profile presentation."""

from __future__ import annotations

import time
from contextlib import ExitStack
from datetime import UTC, datetime

from metamemory_framework.container.signature import unified_method

from ..domain.models import MemoryEntry, MemoryEpisode, PublishedItem
from ..domain.repository import transactional
from .access import is_owner, principal


def _human(context, tenant, evolution):
    who = principal(context, tenant)
    if who["principal_kind"] != "human" or who["role"] != "admin" or not who["owner_actor"]:
        evolution.fail("NOT_FOUND", "Owner action is unavailable")
        return None
    return who


def _entry(input, context, tenant, evolution):
    mid = input.get("memory_id", "")
    entry = context.deps["store"].entries.get(mid) if isinstance(mid, str) else None
    if entry is None or not _accessible(context, tenant, entry):
        evolution.fail("NOT_FOUND", "Memory not found")
        return None
    return entry


def _audit(context, tenant, action, mid):
    audit = context.deps.get("audit")
    if audit:
        audit.append(tenant.actor, action, mid, tenant_id=tenant.tenant_id, detail={})


def _view(store, entry):
    refs = store.db.query("SELECT source_id,source_revision FROM profile_sources WHERE profile_id=?", (entry.entry_id,))
    state = entry.profile_state
    for ref in refs:
        source = store.entries.get(ref["source_id"])
        if (
            source is None
            or source.policy_revision != ref["source_revision"]
            or source.stale
            or source.gray_forgotten
            or source.conflict_pending
            or source.valid_to
        ):
            state = "stale"
    grants = store.db.query(
        "SELECT authorization_id,credential_id AS key_id,purpose,expires_at,status FROM sensitive_permissions "
        "WHERE entry_id=? ORDER BY authorization_id",
        (entry.entry_id,),
    )
    return {
        "memory_id": entry.entry_id,
        "content": entry.object_value,
        "memory_layer": entry.memory_layer,
        "revision": entry.policy_revision,
        "profile_state": state,
        "profile_audience": entry.profile_audience,
        "source_ids": [r["source_id"] for r in refs],
        "authorizations": [dict(r) for r in grants],
        "opportunity": _opportunity_view(store, entry, state),
    }


def _opportunity_view(store, entry, state):
    rows = (
        store.db.query(
            "SELECT revision,enabled,kind,expires_at,profile_revision FROM opportunity_listings WHERE profile_id=?",
            (entry.entry_id,),
        )
        if entry.memory_layer == "profile"
        else []
    )
    if not rows:
        return {
            "revision": 0,
            "enabled": False,
            "effective": False,
            "kind": None,
            "expires_at": None,
            "profile_revision": None,
        }
    row = dict(rows[0])
    row["enabled"] = bool(row["enabled"])
    row["effective"] = bool(
        row["enabled"]
        and row["expires_at"] > time.time()
        and row["profile_revision"] == entry.policy_revision
        and state == "published"
        and not (entry.stale or entry.gray_forgotten or entry.conflict_pending or entry.valid_to)
    )
    return row


@unified_method("layer.list", 1, "data")
def layer_list(input, output, context, tenant, metrics, evolution):
    who = principal(context, tenant)
    limit, after = input.get("limit", 50), input.get("after", "")
    if type(limit) is not int or not 1 <= limit <= 100 or not isinstance(after, str) or len(after) > 128:
        evolution.fail("VALID_FAILED", "Invalid pagination")
        return False
    from .access import scope_for

    where, args = scope_for(context, tenant, "self", "search").predicate()
    rows = context.deps["store"].db.query(
        "SELECT e.entry_id FROM memory_entries e JOIN memory_access access ON access.entry_id=e.entry_id "
        f"WHERE e.tenant_id=? AND e.domain_id=? AND access.owner_actor=? AND e.entry_id>? AND {where} "
        "ORDER BY e.entry_id LIMIT ?",
        (tenant.tenant_id, tenant.domain_id, who["owner_actor"] or "", after, *args, limit + 1),
    )
    store = context.deps["store"]
    items = [_view(store, store.entries[row["entry_id"]]) for row in rows[:limit]]
    if who["principal_kind"] == "agent":
        items = [{k: v for k, v in item.items() if k not in ("source_ids", "authorizations")} for item in items]
    output.update(memories=items, next_cursor=items[-1]["memory_id"] if len(rows) > limit and items else None)
    return True


@unified_method("layer.classify", 1, "orchestration")
@transactional
def layer_classify(input, output, context, tenant, metrics, evolution):
    if not _human(context, tenant, evolution):
        return False
    store = context.deps["store"]
    with store.db.transaction(lock_key="memory-policy:" + str(input.get("memory_id", ""))):
        entry = _entry(input, context, tenant, evolution)
        if entry is None:
            return False
        layer = input.get("memory_layer")
        if layer not in ("sensitive", "factual") or entry.memory_layer == "profile" or input.get("confirm") is not True:
            evolution.fail("VALID_FAILED", "Explicit confirmation and a private layer are required")
            return False
        if layer != entry.memory_layer:
            store.db.execute(
                "UPDATE memory_access SET memory_layer=?,revision=revision+1 WHERE entry_id=?", (layer, entry.entry_id)
            )
            store.db.execute("UPDATE sensitive_permissions SET status='revoked' WHERE entry_id=?", (entry.entry_id,))
            if layer == "sensitive" and entry.anchor_episode:
                store.db.execute(
                    "UPDATE episode_access SET memory_layer='sensitive',revision=revision+1 "
                    "WHERE episode_id=? AND memory_layer!='sensitive'",
                    (entry.anchor_episode,),
                )
            # Escalate raw privacy when one child becomes sensitive; never downgrade a mixed raw source.
            _audit(context, tenant, "layer.classify", entry.entry_id)
        output.update(_view(store, store.entries[entry.entry_id]))
    return True


@unified_method("layer.sensitive_grant", 1, "orchestration")
@transactional
def layer_sensitive_grant(input, output, context, tenant, metrics, evolution):
    who = _human(context, tenant, evolution)
    if who is None:
        return False
    store = context.deps["store"]
    key = input.get("key_id")
    purpose = input.get("purpose")
    ttl = input.get("ttl_seconds", 3600)
    if (
        not isinstance(key, str)
        or purpose not in ("search", "agent-context")
        or type(ttl) is not int
        or not 1 <= ttl <= 2592000
    ):
        evolution.fail("VALID_FAILED", "Grant requires Agent key, purpose and TTL 1..2592000")
        return False
    with store.db.transaction(lock_key="memory-policy:" + str(input.get("memory_id", ""))):
        entry = _entry(input, context, tenant, evolution)
        if entry is None:
            return False
        keys = store.db.query(
            "SELECT 1 FROM api_keys k JOIN credential_owners c ON c.credential_id=k.key_hash "
            "WHERE k.key_hash=? AND k.tenant_id=? AND k.domain_id=? AND k.role='agent' "
            "AND c.principal_kind='agent' AND c.owner_actor=?",
            (key, tenant.tenant_id, tenant.domain_id, who["owner_actor"]),
        )
        if entry.memory_layer != "sensitive" or not keys:
            evolution.fail("NOT_FOUND", "Sensitive memory or delegated Agent not found")
            return False
        aid = store.next_id("permission")
        expires = time.time() + ttl
        store.db.execute(
            "INSERT INTO sensitive_permissions VALUES(?,?,?,?,?,?,?,?)",
            (aid, entry.entry_id, key, who["owner_actor"], purpose, entry.policy_revision, expires, "active"),
        )
        _audit(context, tenant, "layer.sensitive_grant", entry.entry_id)
        output.update(
            authorization_id=aid,
            key_id=key,
            purpose=purpose,
            expires_at=expires,
            status="active",
            revision=entry.policy_revision,
        )
    return True


@unified_method("layer.sensitive_revoke", 1, "orchestration")
@transactional
def layer_sensitive_revoke(input, output, context, tenant, metrics, evolution):
    who = _human(context, tenant, evolution)
    if who is None:
        return False
    db = context.deps["store"].db
    aid = input.get("authorization_id", "")
    rows = db.query(
        "SELECT g.entry_id FROM sensitive_permissions g JOIN memory_entries e ON e.entry_id=g.entry_id "
        "WHERE g.authorization_id=? AND g.owner_actor=? AND e.tenant_id=? AND e.domain_id=?",
        (aid, who["owner_actor"], tenant.tenant_id, tenant.domain_id),
    )
    if not rows:
        evolution.fail("NOT_FOUND", "Permission not found")
        return False
    db.execute("UPDATE sensitive_permissions SET status='revoked' WHERE authorization_id=?", (aid,))
    _audit(context, tenant, "layer.sensitive_revoke", rows[0]["entry_id"])
    output.update(authorization_id=aid, status="revoked")
    return True


@unified_method("layer.profile_create", 1, "orchestration")
@transactional
def layer_profile_create(input, output, context, tenant, metrics, evolution):
    who = _human(context, tenant, evolution)
    if who is None:
        return False
    content = input.get("content")
    refs = input.get("source_ids", [])
    if (
        not isinstance(content, str)
        or not content.strip()
        or len(content) > 8192
        or not isinstance(refs, list)
        or len(refs) > 32
        or any(not isinstance(r, str) or len(r) > 128 for r in refs)
    ):
        evolution.fail("VALID_FAILED", "Profile requires text and at most 32 source references")
        return False
    store = context.deps["store"]
    with ExitStack() as locks:
        for mid in sorted(set(refs)):
            locks.enter_context(store.db.transaction(lock_key="memory-policy:" + mid))
        sources = [store.entries.get(mid) for mid in refs]
        if any(
            e is None
            or not _accessible(context, tenant, e)
            or e.memory_layer == "profile"
            or e.stale
            or e.gray_forgotten
            or e.conflict_pending
            or e.valid_to
            for e in sources
        ):
            evolution.fail("NOT_FOUND", "Profile sources must be your current private memories")
            return False
        eid = store.next_id("ep")
        mid = store.next_id("mem")
        now = datetime.now(UTC).isoformat()
        store.add_episode(
            MemoryEpisode(
                eid,
                tenant.tenant_id,
                tenant.domain_id,
                "profile://" + mid,
                content,
                tenant.actor,
                now,
                owner_actor=who["owner_actor"],
                memory_layer="profile",
            )
        )
        store.add_entry(
            MemoryEntry(
                mid,
                tenant.tenant_id,
                tenant.domain_id,
                who["owner_actor"],
                "profile",
                content,
                "pattern",
                now,
                anchor_episode=eid,
                anchor_span=(0, len(content)),
                source_level="S1",
                confidence=1.0,
                owner_actor=who["owner_actor"],
                memory_layer="profile",
            )
        )
        for source in sources:
            store.db.execute(
                "INSERT INTO profile_sources VALUES(?,?,?)", (mid, source.entry_id, source.policy_revision)
            )
        _audit(context, tenant, "layer.profile_create", mid)
        output.update(_view(store, store.entries[mid]))
    return True


@unified_method("layer.profile_set", 1, "orchestration")
@transactional
def layer_profile_set(input, output, context, tenant, metrics, evolution):
    if not _human(context, tenant, evolution):
        return False
    store = context.deps["store"]
    enabled = input.get("enabled")
    audience = input.get("audience")
    if (
        type(enabled) is not bool
        or audience not in ("public", "contacts")
        or type(input.get("expected_revision")) is not int
    ):
        evolution.fail("VALID_FAILED", "Enable switch, audience and expected_revision are required")
        return False
    with store.db.transaction(lock_key="memory-policy:" + str(input.get("memory_id", ""))):
        entry = _entry(input, context, tenant, evolution)
        if entry is None:
            return False
        if entry.memory_layer != "profile" or entry.policy_revision != input["expected_revision"]:
            evolution.fail("IDEM_CONFLICT", "Profile revision changed; refresh before changing presentation")
            return False
        if enabled and _view(store, entry)["profile_state"] == "stale":
            evolution.fail("VALID_FAILED", "Profile sources changed; create a reviewed draft")
            return False
        state = "published" if enabled else "withdrawn"
        store.db.execute(
            "UPDATE memory_access SET profile_state=?,profile_audience=?,revision=revision+1 WHERE entry_id=?",
            (state, audience, entry.entry_id),
        )
        store.db.execute("UPDATE published_items SET review_status='withdrawn' WHERE entry_id=?", (entry.entry_id,))
        entry.visibility = "L5" if enabled else "L1"
        store.set_entry_visibility(entry)
        if enabled:
            store.save_published(
                PublishedItem(
                    store.next_id("pub"),
                    entry.entry_id,
                    "L5",
                    ["search", "agent-context"],
                    review_status="published",
                    published_at=time.time(),
                    summary=entry.object_value,
                )
            )
            _embed_profile(context, tenant, entry, metrics)  # chg-011 R4：供需语义发现面（未配置=显式计数跳过）
        _audit(context, tenant, "layer.profile_set", entry.entry_id)
        output.update(_view(store, store.entries[entry.entry_id]))
    return True


def _embed_profile(context, tenant, entry, metrics) -> None:
    """发布画像的语义向量（chg-011 R4）：嵌入已配置才计算；未配置/失败显式计数不静默。"""
    embedder = context.deps.get("inference")
    if embedder is None or not getattr(embedder, "embedding_model", ""):
        metrics.counter("network.profile_embed_unconfigured")
        return
    try:
        vecs = embedder.embed([entry.object_value])
    except Exception as exc:  # 显式失败不阻塞发布（向量缺席=语义发现缺席，文字面照常）
        metrics.counter("network.profile_embed_failed")
        context.deps.get("audit") and context.deps["audit"].append(
            tenant.actor, "network.profile_embed_failed", entry.entry_id,
            tenant_id=tenant.tenant_id, detail={"error": type(exc).__name__},
        )
        return
    entry.embedding = vecs[0]
    entry.embedding_model = embedder.embedding_model
    persist = getattr(context.deps["store"], "set_entry_embedding", None)
    if persist is not None:
        persist(entry)
    ledger = context.deps.get("metering")
    tokens = getattr(embedder, "last_embedding_tokens", None)
    if ledger is not None and tokens is not None:
        ledger.record(tenant.tenant_id, "llm.tokens", tokens, source="network.profile_embed")
    metrics.counter("network.profile_embedded")


def _accessible(context, tenant, entry):
    levels = ("L1", "L2", "L3", "L3D", "L4", "L5")
    ceiling = principal(context, tenant)["visibility_ceiling"]
    return (
        is_owner(context, tenant, entry)
        and ceiling in levels
        and entry.visibility in levels[: levels.index(ceiling) + 1]
    )
