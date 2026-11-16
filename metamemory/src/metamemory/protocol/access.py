"""Three-layer privacy policy. Content classification never implies truth or publication."""

from __future__ import annotations

import time


def principal(context, tenant):
    session = context.session
    role = session.get("role", "admin")
    kind = session.get("principal_kind", "agent" if role == "agent" else "human")
    # Only internal trusted calls without a credential use TenantCtx as their human identity.
    owner = session.get("owner_actor", tenant.actor if kind == "human" else None)
    return {
        "tenant_id": tenant.tenant_id,
        "domain_id": tenant.domain_id,
        "actor": tenant.actor,
        "owner_actor": owner,
        "principal_kind": kind,
        "credential_id": session.get("credential_id", ""),
        "role": role,
        "visibility_ceiling": session.get("visibility_ceiling", "L5"),
        "credential_kind": session.get("credential_kind", "api"),
        "account_id": session.get("account_id"),
        "password_version": session.get("password_version"),
    }


def layer_predicate(scope, alias="e"):
    owner = scope.owner_actor if scope.principal_kind == "agent" else (scope.owner_actor or scope.actor)
    owned = f"({alias}.tenant_id=? AND {alias}.domain_id=? AND m.owner_actor=?)"
    owner_args = (scope.tenant_id, scope.domain_id, owner or "")
    if scope.principal_kind == "human":
        private = owned
        args = owner_args
    else:
        private = (
            f"({owned} AND EXISTS (SELECT 1 FROM credential_owners delegated WHERE delegated.credential_id=? "
            "AND delegated.owner_actor=m.owner_actor AND delegated.principal_kind='agent') AND "
            "(m.memory_layer='factual' OR (m.memory_layer='sensitive' AND EXISTS "
            "(SELECT 1 FROM sensitive_permissions g JOIN api_keys k ON k.key_hash=g.credential_id "
            "JOIN credential_owners c ON c.credential_id=k.key_hash "
            "WHERE g.entry_id=m.entry_id AND g.credential_id=? AND g.owner_actor=m.owner_actor "
            "AND g.record_revision=m.revision AND g.purpose=? AND g.status='active' AND g.expires_at>? "
            "AND c.principal_kind='agent' AND c.owner_actor=m.owner_actor "
            f"AND k.tenant_id={alias}.tenant_id AND k.domain_id={alias}.domain_id))))"
        )
        args = (*owner_args, scope.credential_id, scope.credential_id, scope.purpose, time.time())
    contact = (
        "EXISTS (SELECT 1 FROM social_relationships relationship WHERE relationship.state='accepted' AND ("
        f"(json_extract(relationship.party_a,'$.tenant_id')={alias}.tenant_id AND "
        f"json_extract(relationship.party_a,'$.domain_id')={alias}.domain_id "
        "AND json_extract(relationship.party_a,'$.actor')=m.owner_actor "
        "AND json_extract(relationship.party_b,'$.tenant_id')=? AND json_extract(relationship.party_b,'$.domain_id')=? "
        "AND json_extract(relationship.party_b,'$.actor')=?) OR "
        f"(json_extract(relationship.party_b,'$.tenant_id')={alias}.tenant_id AND "
        f"json_extract(relationship.party_b,'$.domain_id')={alias}.domain_id "
        "AND json_extract(relationship.party_b,'$.actor')=m.owner_actor "
        "AND json_extract(relationship.party_a,'$.tenant_id')=? AND json_extract(relationship.party_a,'$.domain_id')=? "
        "AND json_extract(relationship.party_a,'$.actor')=?)))"
    )
    audience_args = (scope.tenant_id, scope.domain_id, owner or "") * 2
    profile = (
        "(m.memory_layer='profile' AND m.profile_state='published' AND "
        "(m.profile_audience='public' OR (m.profile_audience='contacts' AND " + contact + ")) AND NOT EXISTS "
        "(SELECT 1 FROM profile_sources ps LEFT JOIN memory_access source_policy ON "
        "source_policy.entry_id=ps.source_id "
        "LEFT JOIN memory_entries original ON original.entry_id=ps.source_id "
        f"WHERE ps.profile_id={alias}.entry_id AND (source_policy.entry_id IS NULL OR original.entry_id IS NULL "
        "OR source_policy.revision!=ps.source_revision OR original.stale=1 OR "
        "original.gray_forgotten=1 OR original.conflict_pending=1 OR original.valid_to IS NOT NULL)))"
    )
    if scope.scope == "self":
        profile = "0=1"
        audience_args = ()
    elif scope.scope == "public":
        profile = "(" + profile + " AND m.profile_audience='public')"
        private = "0=1"
        args = ()
    args = (*args, *audience_args)
    from metamemory_framework.security.credential_policy import credential_live_sql, owner_live_sql

    owner_sql, owner_params = owner_live_sql(f"{alias}.tenant_id", f"{alias}.domain_id", "m.owner_actor")
    args = (*args, *owner_params)
    live = " AND " + owner_sql
    if scope.credential_id:
        current_sql, current_params = credential_live_sql("live")
        live += (
            " AND EXISTS (SELECT 1 FROM api_keys live WHERE live.key_hash=? "
            "AND live.tenant_id=? AND live.domain_id=? AND live.actor=? AND " + current_sql + ")"
        )
        args = (*args, scope.credential_id, scope.tenant_id, scope.domain_id, scope.actor, *current_params)
    return (
        f"EXISTS (SELECT 1 FROM memory_access m WHERE m.entry_id={alias}.entry_id "
        f"AND m.owner_actor!='' AND ({private} OR {profile}){live})",
        args,
    )


def raw_predicate(scope, alias="p"):
    owner = scope.owner_actor if scope.principal_kind == "agent" else (scope.owner_actor or scope.actor)
    args = (scope.tenant_id, scope.domain_id, owner or "")
    layer = ""
    if scope.principal_kind == "agent":
        layer = (
            " AND x.memory_layer='factual' AND EXISTS (SELECT 1 FROM credential_owners c "
            "WHERE c.credential_id=? AND c.owner_actor=x.owner_actor AND c.principal_kind='agent')"
        )
        args = (*args, scope.credential_id)
    if scope.credential_id:
        from metamemory_framework.security.credential_policy import credential_live_sql

        current_sql, current_params = credential_live_sql("k")
        layer += (
            " AND EXISTS (SELECT 1 FROM api_keys k WHERE k.key_hash=? "
            "AND k.tenant_id=? AND k.domain_id=? AND k.actor=? AND " + current_sql + ")"
        )
        args = (*args, scope.credential_id, scope.tenant_id, scope.domain_id, scope.actor, *current_params)
    return (
        f"EXISTS (SELECT 1 FROM episode_access x WHERE x.episode_id={alias}.episode_id "
        f"AND {alias}.tenant_id=? AND {alias}.domain_id=? AND x.owner_actor=? AND x.owner_actor!='' {layer})",
        args,
    )


def scope_for(context, tenant, scope="self", purpose=None):
    from ..domain.repository import ReadScope

    p = principal(context, tenant)
    return ReadScope(
        tenant.tenant_id,
        tenant.domain_id,
        tenant.actor,
        scope,
        purpose or "search",
        p["visibility_ceiling"],
        p["principal_kind"],
        p["owner_actor"],
        p["credential_id"],
    )


def may_read(context, tenant, entry_id, purpose=None, scope="network"):
    policy = scope_for(context, tenant, scope, purpose)
    where, args = policy.predicate()
    return bool(
        context.deps["store"].db.query(
            f"SELECT 1 FROM memory_entries e WHERE e.entry_id=? AND {where}", (entry_id, *args)
        )
    )


def may_read_raw(context, tenant, episode_id):
    policy = scope_for(context, tenant)
    where, args = raw_predicate(policy)
    return bool(
        context.deps["store"].db.query(
            f"SELECT 1 FROM memory_episodes p WHERE p.episode_id=? AND {where}", (episode_id, *args)
        )
    )


def is_owner(context, tenant, entry):
    p = principal(context, tenant)
    return bool(
        p["owner_actor"]
        and entry.tenant_id == tenant.tenant_id
        and entry.domain_id == tenant.domain_id
        and entry.owner_actor == p["owner_actor"]
    )


def external_view(item):
    # No private anchor, source URI, annotations, raw history or evidence coordinates leave with a profile.
    keys = ("memory_id", "content", "memory_layer", "confidence_label", "source_level", "score", "tokens", "packed")
    return {k: item[k] for k in keys if k in item}


class ScopedInference:
    """Default-deny model egress; a read grant is not blanket permission to call external providers."""

    def __init__(self, provider, context, tenant):
        self.provider, self.context, self.tenant = provider, context, tenant

    def _allowed(self):
        store = self.context.deps["store"]
        who = principal(self.context, self.tenant)
        owner = who["owner_actor"]
        if not owner or who.get("credential_kind") in ("task", "browser"):
            return False
        credential = who["credential_id"]
        if credential:
            from metamemory_framework.security.credential_policy import credential_live_sql

            current_sql, current_params = credential_live_sql("k")
            rows = store.db.query(
                "SELECT k.actor,k.tenant_id,k.domain_id,k.role,c.owner_actor,c.principal_kind "
                "FROM api_keys k LEFT JOIN credential_owners c ON c.credential_id=k.key_hash WHERE k.key_hash=? AND "
                + current_sql,
                (credential, *current_params),
            )
            if not rows:
                return False
            row = rows[0]
            if (row["tenant_id"], row["domain_id"], row["actor"]) != (
                self.tenant.tenant_id,
                self.tenant.domain_id,
                self.tenant.actor,
            ):
                return False
            if who["principal_kind"] == "agent" and (row["principal_kind"] != "agent" or row["owner_actor"] != owner):
                return False
        episode = self.context.session.get("model_episode_id")
        ids = self.context.session.get("model_record_ids", [])
        if not episode and not ids:
            return False
        if episode:
            source = store.episodes.get(episode)
            if (
                source is None
                or source.memory_layer != "factual"
                or source.owner_actor != owner
                or not may_read_raw(self.context, self.tenant, episode)
            ):
                return False
        for mid in ids:
            entry = store.entries.get(mid)
            if (
                entry is None
                or entry.memory_layer != "factual"
                or entry.stale
                or entry.gray_forgotten
                or entry.conflict_pending
                or entry.valid_to
                or not is_owner(self.context, self.tenant, entry)
                or not may_read(self.context, self.tenant, mid, "agent-context", "self")
            ):
                return False
        return True

    def __getattr__(self, name):
        if name in ("model", "embedding_model", "rerank_model"):
            return getattr(self.provider, name, "") if self._allowed() else ""
        if name in ("config", "base_url"):
            return getattr(self.provider, name)
        raise AttributeError(name)

    def complete(self, request):
        if not self._allowed():
            from metamemory_framework.container.policy import DependencyError

            raise DependencyError(
                "memory_layer_egress_denied: external model processing is not authorized for these sources"
            )
        return self.provider.complete(request)

    def embed(self, texts):
        if not self._allowed():
            from metamemory_framework.container.policy import DependencyError

            raise DependencyError("memory_layer_egress_denied: embedding sensitive or unclassified data is forbidden")
        result = self.provider.embed(texts)
        return result

    @property
    def last_embedding_tokens(self):
        return self.provider.last_embedding_tokens
