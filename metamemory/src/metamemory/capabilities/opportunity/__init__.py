"""opportunity 能力包（ADR-007）：供需发现（画像发布之上的撮合线索面）。"""

from __future__ import annotations

from metamemory.kernel import Kernel, PackInstance
from metamemory_framework.pack import PackSpec
from metamemory_framework.resources import asset_path

PACK = PackSpec(
    name="opportunity",
    version=1,
    provides=("opportunity.discovery",),
    requires=("layers.profiles.published",),
    schemas=("sqlite_opportunity_tables.sql",),
)


def install(kernel: Kernel, instance: PackInstance) -> None:
    """装载 listing schema 并构造发现服务（实现自 protocol/opportunities.py，R4 归位）。"""
    from metamemory.memory.protocol.opportunities import OpportunityService

    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    service = OpportunityService(kernel)
    kernel.opportunities = service
    instance.services["opportunity.discovery"] = service
