"""social 能力包（ADR-007）：联系人关系与定向共享。"""

from __future__ import annotations

from metamemory.kernel import Kernel, PackInstance
from metamemory_framework.pack import PackSpec
from metamemory_framework.resources import asset_path

PACK = PackSpec(
    name="social",
    version=1,
    provides=("social.relationships",),
    requires=("layers.profiles.published",),
    schemas=("sqlite_social_tables.sql",),
)


def install(kernel: Kernel, instance: PackInstance) -> None:
    """装载联系人 schema；ContactPolicy 注册在 R3（ADR-008）接入。"""
    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
