"""能力包登记处（ADR-007）：全部 PackSpec 与拓扑安装入口。

R2：包安装承担 schema 归属与包私有服务构造（实现代码仍在 protocol/，R4 物理归位）。
"""

from __future__ import annotations

from metamemory.capabilities.document import PACK as DOCUMENT
from metamemory.capabilities.entity import PACK as ENTITY
from metamemory.capabilities.followup import PACK as FOLLOWUP
from metamemory.capabilities.identity import PACK as IDENTITY
from metamemory.capabilities.intent import PACK as INTENT
from metamemory.capabilities.layering import PACK as LAYERING
from metamemory.capabilities.network import PACK as NETWORK
from metamemory.capabilities.opportunity import PACK as OPPORTUNITY
from metamemory.capabilities.org import PACK as ORG
from metamemory.capabilities.social import PACK as SOCIAL
from metamemory.capabilities.theme import PACK as THEME
from metamemory.capabilities.trust import PACK as TRUST
from metamemory.memory.protocol.actions import SUBSTRATE_SPEC
from metamemory_framework.pack import PackSpec

#: 当前装配的全部包（基底 spec 用于 requires/provides 校验，不参与包安装）
PACKS: list[PackSpec] = [
    IDENTITY, LAYERING, SOCIAL, INTENT, OPPORTUNITY, FOLLOWUP,
    ORG, NETWORK, THEME, ENTITY, TRUST, DOCUMENT,
]

__all__ = ["PACKS", "SUBSTRATE_SPEC"]
