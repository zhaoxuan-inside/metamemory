"""能力包登记处（ADR-007）：全部 PackSpec 与拓扑安装入口。

R2：包安装承担 schema 归属与包私有服务构造（实现代码仍在 protocol/，R4 物理归位）。
"""

from __future__ import annotations

from metamemory.packs.document import PACK as DOCUMENT
from metamemory.packs.entity import PACK as ENTITY
from metamemory.packs.followup import PACK as FOLLOWUP
from metamemory.packs.identity import PACK as IDENTITY
from metamemory.packs.intent import PACK as INTENT
from metamemory.packs.layering import PACK as LAYERING
from metamemory.packs.network import PACK as NETWORK
from metamemory.packs.opportunity import PACK as OPPORTUNITY
from metamemory.packs.org import PACK as ORG
from metamemory.packs.social import PACK as SOCIAL
from metamemory.packs.theme import PACK as THEME
from metamemory.packs.trust import PACK as TRUST
from metamemory.protocol.actions import SUBSTRATE_SPEC
from metamemory_framework.pack import PackSpec

#: 当前装配的全部包（基底 spec 用于 requires/provides 校验，不参与包安装）
PACKS: list[PackSpec] = [
    IDENTITY, LAYERING, SOCIAL, INTENT, OPPORTUNITY, FOLLOWUP,
    ORG, NETWORK, THEME, ENTITY, TRUST, DOCUMENT,
]

__all__ = ["PACKS", "SUBSTRATE_SPEC"]
