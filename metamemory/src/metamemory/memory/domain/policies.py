"""读策略 SPI（ADR-008）：可读性谓词 = 授权分支（grants，OR 组合）。

本模块属**基底数据面**（domain 层）：ReadScope 按 scope 组合授权分支，产品分支由
能力包在安装期注册（layering 的委托链/画像分支等），基底只持有归属默认——
domain 零 protocol import（分层方向由 audit_project 强制）。
某 scope 无任何分支 = 不可读（fail-closed）。
"""

from __future__ import annotations

from typing import Protocol

from metamemory.memory.domain.repository import ReadScope


class Grant(Protocol):
    """授权分支：贡献一个完整 OR 子句（含自身的活性判定与别名作用域）；无关时返回 None。"""

    name: str

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None: ...


class PolicySet:
    """一次裁决的组合结果：条目侧与原文侧均为 grants OR 组合。"""

    def __init__(
        self,
        grants: tuple[Grant, ...] = (),
        raw_grants: tuple[Grant, ...] = (),
    ) -> None:
        self.grants = grants
        self.raw_grants = raw_grants

    def compose(self, scope: ReadScope, alias: str = "e") -> tuple[str, tuple]:
        branches: list[str] = []
        params: list = []
        for grant in self.grants:
            branch = grant.branch(scope, alias)
            if branch is not None:
                branches.append(branch[0])
                params.extend(branch[1])
        if not branches:
            return "0=1", ()  # fail-closed：无授权分支 = 不可读
        return "(" + " OR ".join(f"({b})" for b in branches) + ")", tuple(params)

    def compose_raw(self, scope: ReadScope, alias: str = "p") -> tuple[str, tuple]:
        branches: list[str] = []
        params: list = []
        for grant in self.raw_grants:
            branch = grant.branch(scope, alias)
            if branch is not None:
                branches.append(branch[0])
                params.extend(branch[1])
        if not branches:
            return "0=1", ()
        return "(" + " OR ".join(f"({b})" for b in branches) + ")", tuple(params)


class PolicyRegistry:
    """读策略注册表：能力包安装期登记；compose 恒以基底默认为底（包分支叠加）。"""

    def __init__(self) -> None:
        self._grants: dict[str, list[Grant]] = {}
        self._raw_grants: dict[str, list[Grant]] = {}

    def register_grant(self, policy: Grant, scopes: tuple[str, ...]) -> None:
        for scope in scopes:
            self._grants.setdefault(scope, []).append(policy)

    def register_raw_grant(self, policy: Grant, scopes: tuple[str, ...]) -> None:
        for scope in scopes:
            self._raw_grants.setdefault(scope, []).append(policy)

    def compose(self, scope: str) -> PolicySet:
        default = substrate_defaults()
        return PolicySet(
            grants=tuple(default.grants) + tuple(self._grants.get(scope, ())),
            raw_grants=tuple(default.raw_grants) + tuple(self._raw_grants.get(scope, ())),
        )


class OwnedGrant:
    """基底归属授权分支（human）：memory_access owner 匹配 + 活性判定。

    agent 的委托链语义（credential_owners + sensitive_permissions）归 layering 包；
    本分支对 agent 返回 None——包缺席部署中 agent 无授权分支（fail-closed）。
    """

    name = "owned"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.scope == "public" or scope.principal_kind == "agent":
            return None  # 公开面无归属分支；agent 分支由 layering 包提供
        owner = scope.owner_actor or scope.actor
        base, args = _entry_owner_exists(scope, alias, owner)
        # 活性判定在 EXISTS 内部（m 别名作用域）：去掉收尾括号再补回
        inner = base[:-1] + " AND " + _owner_live(scope, alias) + ")"
        if scope.credential_id:
            clause, clause_args = _credential_live(scope)
            inner += " AND " + clause
            args = (*args, *clause_args)
        return inner, args


class RawOwnedGrant:
    """原文层归属授权分支（human）：episode_access owner 匹配（+凭证活性）。

    agent 的 factual/委托链分支归 layering 包（AgentRawGrant）；本分支对 agent 返回 None。
    """

    name = "raw-owned"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.principal_kind == "agent":
            return None
        owner = scope.owner_actor or scope.actor
        sql = (
            f"EXISTS (SELECT 1 FROM episode_access x WHERE x.episode_id={alias}.episode_id "
            f"AND {alias}.tenant_id=? AND {alias}.domain_id=? AND x.owner_actor=? AND x.owner_actor!='')"
        )
        args: list = [scope.tenant_id, scope.domain_id, owner or ""]
        if scope.credential_id:
            clause, clause_args = _credential_live(scope)
            sql += " AND " + clause
            args.extend(clause_args)
        return sql, tuple(args)


def _entry_owner_exists(scope: ReadScope, alias: str, owner: str) -> tuple[str, tuple]:
    sql = (
        f"EXISTS (SELECT 1 FROM memory_access m WHERE m.entry_id={alias}.entry_id "
        f"AND m.owner_actor!='' AND {alias}.tenant_id=? AND {alias}.domain_id=? AND m.owner_actor=?)"
    )
    return sql, (scope.tenant_id, scope.domain_id, owner or "")


def _owner_live(scope: ReadScope, alias: str) -> str:
    from metamemory_framework.security.credential_policy import owner_live_sql

    owner_sql, _ = owner_live_sql(f"{alias}.tenant_id", f"{alias}.domain_id", "m.owner_actor")
    live_sql: str = owner_sql
    return live_sql


def _credential_live(scope: ReadScope) -> tuple[str, tuple]:
    from metamemory_framework.security.credential_policy import credential_live_sql

    current_sql, current_params = credential_live_sql("live")
    sql = (
        "EXISTS (SELECT 1 FROM api_keys live WHERE live.key_hash=? "
        "AND live.tenant_id=? AND live.domain_id=? AND live.actor=? AND " + current_sql + ")"
    )
    return sql, (scope.credential_id, scope.tenant_id, scope.domain_id, scope.actor, *current_params)


def substrate_defaults() -> PolicySet:
    """基底默认策略集：human 归属可读 + 原文归属可读；agent 分支由 layering 包注册。"""
    return PolicySet(
        grants=(OwnedGrant(),),
        raw_grants=(RawOwnedGrant(),),
    )
