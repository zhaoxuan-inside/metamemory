"""followup 能力包（ADR-007）：机会线索的本人私有跟进状态。"""

from __future__ import annotations

from metamemory.kernel import Kernel, PackInstance
from metamemory_framework.pack import PackSpec
from metamemory_framework.resources import asset_path

PACK = PackSpec(
    name="followup",
    version=1,
    provides=("opportunity.followups",),
    requires=("opportunity.discovery",),
    schemas=("sqlite_followup_tables.sql",),
)


def install(kernel: Kernel, instance: PackInstance) -> None:
    """装载跟进 schema 并构造跟进服务（复用 opportunity.discovery，禁直读他包表）。"""
    from metamemory.memory.protocol.followups import FollowupService

    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    service = FollowupService(kernel)
    kernel.followups = service
    instance.services["opportunity.followups"] = service
