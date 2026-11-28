"""theme 能力包（chg-012 R3）：主题卷——泛化载体（business/04 L3）。

无模型词面聚类（memory_terms 共现 union-find）为当前单一最佳路径；嵌入邻域聚类
为配置嵌入后的增强位。卷 digest 引用成员条目 id（锚点引用），漂移懒惰计算+超阈 stale+重算。
"""

from __future__ import annotations

from metamemory.memory.protocol import theme as _theme_actions  # noqa: F401  import 即注册（包侧引导）
from metamemory_framework.pack import ActionSpec, PackSpec
from metamemory_framework.resources import asset_path

PACK = PackSpec(
    name="theme",
    version=1,
    provides=("theme.volumes",),
    requires=("identity.credentials",),
    schemas=("sqlite_theme_tables.sql",),
    actions=(
        ActionSpec("theme_consolidate", "theme.consolidate", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("theme_list", "theme.list", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("theme_rebuild", "theme.rebuild", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message="主题卷重算仅限人类所有者"),
    ),
)


def install(kernel, instance) -> None:
    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    instance.services["theme.volumes"] = _theme_actions
