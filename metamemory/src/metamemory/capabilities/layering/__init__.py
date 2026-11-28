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
    """装载三层/画像 schema，并把委托链/画像读策略注册进注册表（ADR-008）。"""
    from metamemory.capabilities.layering import policy as layer_policy

    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    layer_policy.register(kernel.read_policies)
    instance.services["layers.classify"] = layer_policy
