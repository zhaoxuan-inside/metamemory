"""layering 读策略（ADR-008）：agent 委托链授权分支与画像发布分支。

SQL 从原 access.layer_predicate 逐句迁移（行为等价）：
- AgentLayerGrant：agent 按 credential_owners 委托 + sensitive_permissions 逐条授权；
- ProfileGrant：画像发布态/受众（public | contacts=accepted 关系）+ profile_sources 源失效级联。
本包安装期注册进 PolicyRegistry；包缺席部署中 agent/画像面不可读（fail-closed）。
"""

from __future__ import annotations

import time

from metamemory.memory.domain.repository import ReadScope
from metamemory_framework.stores.interfaces import json_text


def _json_text_fn(dialect: str):
    return lambda column, key: json_text(dialect, column, key)


class AgentLayerGrant:
    """agent 归属分支：委托链 + factual/已授权 sensitive（human 归属分支由基底提供）。"""

    name = "agent-layer"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.principal_kind != "agent" or scope.scope == "public":
            return None
        owner = scope.owner_actor or ""
        owned = f"({alias}.tenant_id=? AND {alias}.domain_id=? AND m.owner_actor=?)"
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
        # 分支参数顺序：owned 三参 + 委托凭证 + 敏感授权（凭证/用途/时效）——与旧谓词一致
        branch_args = (
            scope.tenant_id, scope.domain_id, owner,
            scope.credential_id, scope.credential_id, scope.purpose, time.time(),
        )
        return _with_liveness(scope, alias, private, branch_args)


class ProfileGrant:
    """画像发布分支：profile_state=published + 受众（public | contacts）+ 源失效级联。"""

    name = "profile"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.scope == "self":
            return None  # 自己的检索面不含画像层（旧语义：self profile=0=1）
        owner = scope.owner_actor if scope.principal_kind == "agent" else (scope.owner_actor or scope.actor)

        def jtext(column: str, key: str) -> str:
            return json_text(scope.dialect, column, key)

        contact = (
            "EXISTS (SELECT 1 FROM social_relationships relationship WHERE relationship.state='accepted' AND ("
            f"({jtext('relationship.party_a', 'tenant_id')}={alias}.tenant_id AND "
            f"{jtext('relationship.party_a', 'domain_id')}={alias}.domain_id "
            f"AND {jtext('relationship.party_a', 'actor')}=m.owner_actor "
            f"AND {jtext('relationship.party_b', 'tenant_id')}=? "
            f"AND {jtext('relationship.party_b', 'domain_id')}=? "
            f"AND {jtext('relationship.party_b', 'actor')}=?) OR "
            f"({jtext('relationship.party_b', 'tenant_id')}={alias}.tenant_id AND "
            f"{jtext('relationship.party_b', 'domain_id')}={alias}.domain_id "
            f"AND {jtext('relationship.party_b', 'actor')}=m.owner_actor "
            f"AND {jtext('relationship.party_a', 'tenant_id')}=? "
            f"AND {jtext('relationship.party_a', 'domain_id')}=? "
            f"AND {jtext('relationship.party_a', 'actor')}=?)))"
        )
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
        audience_args = (scope.tenant_id, scope.domain_id, owner or "") * 2
        if scope.scope == "public":
            profile = "(" + profile + " AND m.profile_audience='public')"
        sql, args = _with_liveness(scope, alias, profile, (*audience_args,))
        return sql, args


def _with_liveness(scope: ReadScope, alias: str, branch_sql: str, branch_args: tuple) -> tuple[str, tuple]:
    """包分支统一携带活性判定（账号状态 + 凭证活性），与旧 layer_predicate 完全一致。"""
    from metamemory_framework.security.credential_policy import credential_live_sql, owner_live_sql

    owner_sql, owner_params = owner_live_sql(f"{alias}.tenant_id", f"{alias}.domain_id", "m.owner_actor")
    live = " AND " + owner_sql
    args = list(branch_args)
    args.extend(owner_params)
    if scope.credential_id:
        current_sql, current_params = credential_live_sql("live")
        live += (
            " AND EXISTS (SELECT 1 FROM api_keys live WHERE live.key_hash=? "
            "AND live.tenant_id=? AND live.domain_id=? AND live.actor=? AND " + current_sql + ")"
        )
        args.extend((scope.credential_id, scope.tenant_id, scope.domain_id, scope.actor, *current_params))
    sql = (
        f"EXISTS (SELECT 1 FROM memory_access m WHERE m.entry_id={alias}.entry_id "
        f"AND m.owner_actor!='' AND ({branch_sql}){live})"
    )
    return sql, tuple(args)


def register(registry) -> None:
    """包安装期注册：agent 委托分支（self/network）+ 画像分支（network/public）+ agent 原文分支。"""
    registry.register_grant(AgentLayerGrant(), ("self", "network"))
    registry.register_grant(ProfileGrant(), ("network", "public"))
    registry.register_raw_grant(AgentRawGrant(), ("self", "network", "public"))


class AgentRawGrant:
    """agent 原文层授权分支：factual 限定 + 委托链匹配（原 raw_predicate 的 agent 分支）。"""

    name = "agent-raw"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.principal_kind != "agent":
            return None
        owner = scope.owner_actor or ""
        sql = (
            f"EXISTS (SELECT 1 FROM episode_access x WHERE x.episode_id={alias}.episode_id "
            f"AND {alias}.tenant_id=? AND {alias}.domain_id=? AND x.owner_actor=? AND x.owner_actor!='' "
            "AND x.memory_layer='factual' AND EXISTS (SELECT 1 FROM credential_owners c "
            "WHERE c.credential_id=? AND c.owner_actor=x.owner_actor AND c.principal_kind='agent'))"
        )
        args: list = [scope.tenant_id, scope.domain_id, owner, scope.credential_id]
        if scope.credential_id:
            from metamemory_framework.security.credential_policy import credential_live_sql

            current_sql, current_params = credential_live_sql("k")
            sql += (
                " AND EXISTS (SELECT 1 FROM api_keys k WHERE k.key_hash=? "
                "AND k.tenant_id=? AND k.domain_id=? AND k.actor=? AND " + current_sql + ")"
            )
            args.extend((scope.credential_id, scope.tenant_id, scope.domain_id, scope.actor, *current_params))
        return sql, tuple(args)
