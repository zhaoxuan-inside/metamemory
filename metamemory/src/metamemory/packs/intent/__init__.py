"""intent 能力包（ADR-007）：意图状态机（双入口/确认卡/配额/到期扫描）。

intent_details 是意图作为记忆类型的存储（ADR 14，随基底核心 schema）；
本包承载状态机动作与生命周期服务。
"""

from __future__ import annotations

from metamemory.kernel import Kernel, PackInstance
from metamemory_framework.pack import PackSpec

PACK = PackSpec(
    name="intent",
    version=1,
    provides=("intents.lifecycle",),
)


def install(kernel: Kernel, instance: PackInstance) -> None:
    """意图状态机步骤（intent.*）随基底动作表注册；生命周期句柄在 R4 接出。"""
    instance.services["intents.lifecycle"] = kernel
