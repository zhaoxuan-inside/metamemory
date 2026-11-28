"""读取身份与出站闸：principal/读范围/单条可读判定/模型出站默认拒绝。

可读性谓词由读策略 SPI 组合（ADR-008，domain/policies.py）：基底归属分支 +
能力包注册的产品分支（layering 委托链/画像、identity 活性细化等）。
内容分层（sensitive/factual/profile）永远不蕴含"真实或已发布"。
"""

from __future__ import annotations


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
        "org_tenant": session.get("org_tenant"),
        "org_role": session.get("org_role"),
    }


def scope_for(context, tenant, scope="self", purpose=None):
    """构造读范围：读策略集来自注册表（能力包安装期登记），包缺席=基底默认（ADR-008）。"""
    from ..domain.repository import ReadScope

    p = principal(context, tenant)
    registry = context.deps.get("read_policies")
    policy_set = registry.compose(scope) if registry is not None else None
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
        policy_set,
        dialect=context.config.get("storage", {}).get("backend", "sqlite"),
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
    where, args = policy.raw_predicate()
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
