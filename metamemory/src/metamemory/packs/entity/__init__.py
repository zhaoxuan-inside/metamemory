"""entity 能力包（chg-012 R1）：实体合并治理面。

三段消歧的规则段在摄取管道（组织注册名/别名精确）；嵌入候选段与批量 LLM 裁决段
依赖配置嵌入（另立增量）；本包承载人裁出口（entity.merge）与撤销面（merge_undo）——
错的合并必须可撤销且可追溯（血缘 stale 级联）。
"""

from __future__ import annotations

from metamemory.protocol import entity as _entity_actions  # noqa: F401  import 即注册（包侧引导）
from metamemory_framework.pack import ActionSpec, PackSpec
from metamemory_framework.resources import asset_path

ENTITY_HUMAN = "实体合并治理仅限人类所有者"

PACK = PackSpec(
    name="entity",
    version=1,
    provides=("entity.governance",),
    requires=("identity.credentials",),
    schemas=(),  # entity_links 随 core schema（chg-012）
    actions=(
        ActionSpec("entity_merge", "entity.merge", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ENTITY_HUMAN),
        ActionSpec("entity_merge_undo", "entity.merge_undo", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=ENTITY_HUMAN),
    ),
)


def install(kernel, instance) -> None:
    instance.services["entity.governance"] = _entity_actions
