"""org 读策略（chg-011 R1，ADR-008 SPI）：组织域成员分支。

裁定：成员资格即组织域判据——
- factual/profile 层：accepted 成员按视野档可读（L1 仅作者）；
- sensitive 层：仅作者本人（跨成员分享走既有 sensitive_permissions 逐条授权，本分支不放大）；
- 原文层（raw）：factual 对成员开放，sensitive 仅作者。
凭证活性由身份层负责（组织上下文里凭证属于个人租户，本分支以成员资格为判据——
成员行 state=accepted 即活性；成员被移除/退出即刻失权）。
"""

from __future__ import annotations

from metamemory.memory.domain.repository import ReadScope


class OrgMembershipGrant:
    """组织域条目分支：accepted 成员 × factual/profile（L1 作者限定）× sensitive（作者限定）。"""

    name = "org-membership"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.principal_kind != "human":
            return None
        member = (
            f"({alias}.tenant_id=? AND {alias}.domain_id=? AND EXISTS ("
            f"SELECT 1 FROM orgs o WHERE o.tenant_id={alias}.tenant_id) AND EXISTS ("
            f"SELECT 1 FROM org_members mem WHERE mem.tenant_id={alias}.tenant_id "
            "AND mem.personal_actor=? AND mem.state='accepted') "
            "AND (m.memory_layer IN ('factual','profile') OR m.owner_actor=?) "
            f"AND ({alias}.visibility!='L1' OR m.owner_actor=?))"
        )
        args = (scope.tenant_id, scope.domain_id, scope.actor, scope.actor, scope.actor)
        sql = (
            f"EXISTS (SELECT 1 FROM memory_access m WHERE m.entry_id={alias}.entry_id "
            f"AND m.owner_actor!='' AND ({member}))"
        )
        return sql, args


class OrgRawGrant:
    """组织域原文层分支：factual 对成员开放，sensitive 仅作者（episode_access 判据）。"""

    name = "org-raw"

    def branch(self, scope: ReadScope, alias: str) -> tuple[str, tuple] | None:
        if scope.principal_kind != "human":
            return None
        sql = (
            f"EXISTS (SELECT 1 FROM episode_access x WHERE x.episode_id={alias}.episode_id "
            f"AND {alias}.tenant_id=? AND {alias}.domain_id=? AND x.owner_actor!='' AND ("
            "x.memory_layer='factual' OR (x.memory_layer='sensitive' AND x.owner_actor=?)) AND EXISTS ("
            f"SELECT 1 FROM org_members mem WHERE mem.tenant_id={alias}.tenant_id "
            "AND mem.personal_actor=? AND mem.state='accepted'))"
        )
        return sql, (scope.tenant_id, scope.domain_id, scope.actor, scope.actor)


def register(registry) -> None:
    """包安装期注册：组织域条目分支（self/network）+ 原文分支。包缺席=组织域不可读（fail-closed）。"""
    registry.register_grant(OrgMembershipGrant(), ("self", "network"))
    registry.register_raw_grant(OrgRawGrant(), ("self", "network", "public"))
