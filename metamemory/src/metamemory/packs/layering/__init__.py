"""layering 能力包（ADR-007）：三层记忆/画像/敏感授权。"""

from __future__ import annotations

from metamemory.kernel import Kernel, PackInstance
from metamemory_framework.pack import PackSpec
from metamemory_framework.resources import asset_path

PACK = PackSpec(
    name="layering",
    version=1,
    provides=("layers.classify", "layers.sensitive_authz", "layers.profiles.published"),
    requires=("identity.credentials",),
    schemas=("sqlite_layer_tables.sql",),
)


def install(kernel: Kernel, instance: PackInstance) -> None:
    """装载三层/画像 schema；读策略注册在 R3（ADR-008）接入。"""
    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
