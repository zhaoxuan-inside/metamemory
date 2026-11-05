"""测试公共件：sys.path 引导 + 六段签名支撑类型快捷构造（ADR-001 v2）。"""
from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
CODE_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = CODE_ROOT.parent          # 仓库根：同级项目 metamemory-console / metamemory-eval
for path in (str(SRC), str(CODE_ROOT), str(REPO_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from metamemory_framework.container.types import Context, Evolution, TenantCtx  # noqa: E402
from metamemory_framework.observe.metrics import MetricsImpl  # noqa: E402
from metamemory.domain.store import MemoryStore  # noqa: E402
from metamemory.protocol.authorization import AuthzRegistry  # noqa: E402


def make_tenant() -> TenantCtx:
    return TenantCtx(tenant_id="t1", domain_id="d1", actor="alice", trace_id="trace-1")


def make_context(store: MemoryStore | None = None, deps: dict | None = None) -> Context:
    base = {"store": store or MemoryStore(), "authz": None}
    if deps:
        base.update(deps)
    if base["authz"] is None:
        base["authz"] = AuthzRegistry(base["store"])
    return Context(deps=base, config={})


def stubs(store: MemoryStore | None = None, deps: dict | None = None):
    """返回 (context, tenant, metrics, evolution)——六段签名的后四段。"""
    return make_context(store, deps), make_tenant(), MetricsImpl(), Evolution()


def fake_nli_verdict(prompt: str) -> str:
    """测试替身的 NLI 语义（评测工件口径，非系统路径——ADR-006）：

    断言含于原文（自洽陈述）→ entail；跨文且含否定/取消词 → contradict；其余 entail。
    字段按行首标记解析（prompt 模板句内的【断言】【原文】为说明文字，不参与）。
    """
    def _field(tag: str) -> str:
        marker = f"\n【{tag}】"
        return prompt.split(marker, 1)[1].split("\n")[0] if marker in prompt else ""

    assertion, source = _field("断言"), _field("原文")
    if assertion and source and assertion in source:
        return "entail"  # 自洽：断言即原文自述
    if any(word in prompt for word in ("不是", "不再", "没有", "取消")):
        return "contradict"  # 跨文否定/取消：改口
    return "entail"
