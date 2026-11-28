"""document 能力包（chg-015）：组织文档层——文档一等容器、版本链、章级管道、文档检索。

纪律：版本链 supersede（同链近重复豁免 LSH 折叠——版本修订是语义不是重复）；章级预算
≤32 节；classification→层/档映射（internal=L3、confidential=sensitive、public=L5）；
PDF/DOCX 解析为部署适配器位（parse 显式 PARSER_UNAVAILABLE）。
"""

from __future__ import annotations

from metamemory.memory.protocol import document as _document_actions  # noqa: F401  import 即注册（包侧引导）
from metamemory_framework.pack import ActionSpec, PackSpec
from metamemory_framework.resources import asset_path

DOC_HUMAN = "文档受理/修订仅限人类所有者"

PACK = PackSpec(
    name="document",
    version=1,
    provides=("document.volumes",),
    requires=("identity.credentials",),
    schemas=("sqlite_document_tables.sql",),
    actions=(
        ActionSpec("document_ingest", "document.ingest", roles=frozenset({"admin"}), human_only=True,
                   protocol_entry=True, guard_message=DOC_HUMAN),
        ActionSpec("document_get", "document.get", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("document_list", "document.list", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("document_search", "document.search", roles=frozenset({"admin"}), protocol_entry=True),
        ActionSpec("document_diff", "document.diff", roles=frozenset({"admin"}), protocol_entry=True),
    ),
)


def install(kernel, instance) -> None:
    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    instance.services["document.volumes"] = _document_actions
