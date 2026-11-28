"""org 能力包（chg-011 R1，ADR-010）：组织租户、成员资格、组织域读策略。

组织=多成员的租户（A5）——不新增视野档位，不建 accounts 行（keys.identity_by_id
LEFT JOIN 容忍组织租户无 accounts 行），DEK 按组织租户自动铸造。
动作声明以 PackSpec.actions 为源（ADR-007 R4 形态），handler 注册在 protocol/org.py
（物理归位随 chg-010 R4 统一迁移）。
"""

from __future__ import annotations

from metamemory.memory.protocol import org as _org_actions  # noqa: F401  import 即注册六段动作（包侧引导）
from metamemory_framework.pack import ActionSpec, PackSpec
from metamemory_framework.resources import asset_path

from . import policy as org_policy

ORG_HUMAN = "组织动作仅限人类所有者凭证（agent 委托另立）"

PACK = PackSpec(
    name="org",
    version=1,
    provides=("org.membership",),
    requires=("identity.credentials",),
    schemas=("sqlite_org_tables.sql",),
    actions=(
        ActionSpec("org_create", "org.create", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_invite", "org.invite", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_respond", "org.respond", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_leave", "org.leave", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_remove", "org.remove", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_list", "org.list", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("org_members", "org.members", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("org_verify_submit", "org.verify_submit", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_verify_review", "org.verify_review", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message="核验裁定仅限平台运维凭证（operator）"),
        ActionSpec("org_verify_sweep", "org.verify_sweep", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("org_agent_create", "org.agent_create", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
        ActionSpec("org_transfer_ownership", "org.transfer_ownership", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ORG_HUMAN),
    ),
)


def install(kernel, instance) -> None:
    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    org_policy.register(kernel.read_policies)
    instance.services["org.membership"] = org_policy
