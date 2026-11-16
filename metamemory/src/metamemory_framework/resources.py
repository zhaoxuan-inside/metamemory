"""定位版本化声明式资产；源码目录与安装后的 wheel 使用同一份发行内容。"""

import sys
from pathlib import Path


def asset_root():
    source = Path(__file__).resolve().parents[2]
    if (source / "schemas/sqlite_framework_tables.sql").is_file():
        return source
    installed = Path(sys.prefix) / "share/metamemory"
    if (installed / "schemas/sqlite_framework_tables.sql").is_file():
        return installed
    raise FileNotFoundError("MetaMemory 声明式资产未安装完整")


def asset_path(relative):
    root = asset_root()
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("资产路径不能越过发行目录")
    return target
