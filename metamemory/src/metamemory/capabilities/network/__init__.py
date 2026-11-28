"""network 能力包（chg-011 R3，ADR-011）：主体边、共同出现派生、邻域查询、实体改判。

边纪律：永不携带记忆内容；member_of 边经 ADR-009 事件与成员状态原子一致；
共同出现=组织注册名精确匹配派生候选+组织侧确认（人对人共同出现不做——人名跨租户
消歧未解，宁缺毋滥）。动作声明以 PackSpec.actions 为源，handler 注册在 protocol/network.py。
"""

from __future__ import annotations

from metamemory.memory.protocol import network as _network_actions  # noqa: F401  import 即注册（包侧引导）
from metamemory_framework.pack import ActionSpec, PackSpec
from metamemory_framework.resources import asset_path

NETWORK_HUMAN = "网络边动作仅限人类凭证"

PACK = PackSpec(
    name="network",
    version=1,
    provides=("network.edges",),
    requires=("identity.credentials", "org.membership"),
    schemas=("sqlite_network_tables.sql",),
    actions=(
        ActionSpec("network_pending", "network.pending", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("network_confirm", "network.confirm", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=NETWORK_HUMAN),
        ActionSpec("network_dismiss", "network.dismiss", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=NETWORK_HUMAN),
        ActionSpec("network_query", "network.query", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("entity_reclassify", "entity.reclassify", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=NETWORK_HUMAN),
    ),
    flows=(),
    schedules=(),
    events_publish=(),
    events_subscribe=(
        ("org.member.accepted", "network.on_member_accepted"),
        ("org.member.left", "network.on_member_revoked"),
        ("org.member.removed", "network.on_member_revoked"),
    ),
)


def install(kernel, instance) -> None:
    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    instance.services["network.edges"] = _network_actions
