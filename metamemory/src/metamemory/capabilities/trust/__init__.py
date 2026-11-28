"""trust 能力包（chg-013）：委托范围对象与承诺治理（信任栈 R2）。表随 framework schema。"""

from __future__ import annotations

from metamemory.memory.protocol import trust as _trust_actions  # noqa: F401  import 即注册（包侧引导）
from metamemory_framework.pack import ActionSpec, PackSpec

TRUST_HUMAN = "委托签发仅限人类所有者"

PACK = PackSpec(
    name="trust",
    version=1,
    provides=("trust.mandates",),
    requires=("identity.credentials",),
    schemas=(),
    actions=(
        ActionSpec("mandate_grant", "mandate.grant", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=TRUST_HUMAN),
        ActionSpec("mandate_revoke", "mandate.revoke", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=TRUST_HUMAN),
        ActionSpec("mandate_list", "mandate.list", roles=frozenset({"admin"}), protocol_entry=True),
    ),
)


def install(kernel, instance) -> None:
    instance.services["trust.mandates"] = _trust_actions
