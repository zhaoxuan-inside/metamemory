"""信号框架·采集面（M1 骨架）：keyword 信号与内置 PII/凭证模式。

安全类信号（security=True）只能收紧置信度（P3 fail-closed），由 engine 统一收敛；
模式全部纯 stdlib，未配置模型即可用（P5）。分类器信号源随 M1 后续接入。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SignalHit:
    """一次信号评估结果：security=True 的信号只能收紧（engine 保证）。"""

    signal_id: str
    hit: bool
    confidence: float = 1.0
    security: bool = False
    detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class KeywordSpec:
    """keyword 信号规格（声明式；M1 先代码登记，后续由 assets/signals 装载）。"""

    signal_id: str
    patterns: tuple[str, ...]
    security: bool = False
    case_sensitive: bool = False
    confidence_on_hit: float = 0.95


class KeywordSignal:
    """正则词表信号：任一 pattern 命中即 hit（OR 语义，布尔组合交给 engine）。"""

    def __init__(self, spec: KeywordSpec) -> None:
        self.spec = spec
        flags = 0 if spec.case_sensitive else re.IGNORECASE
        self._res = tuple(re.compile(p, flags) for p in spec.patterns)

    @property
    def signal_id(self) -> str:
        return self.spec.signal_id

    def evaluate(self, text: str) -> SignalHit:
        matches = []
        for res in self._res:
            found = res.search(text)
            if found:
                matches.append(found.group(0))
        if not matches:
            return SignalHit(self.signal_id, False, 1.0, self.spec.security)
        return SignalHit(
            self.signal_id,
            True,
            self.spec.confidence_on_hit,
            self.spec.security,
            {"matches": matches[:8]},
        )


# 内置 PII/凭证模式（v1.1 §8 规则路；分类器路后续接入）
PII_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PII_PHONE_CN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
CREDENTIAL_ASSIGN = re.compile(
    r"(?i)((?:api[_-]?key|password|secret|authorization)\s*[:=]\s*[\"']?)([^\s\"',;]{8,})"
)
BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_.~+/=-]{12,}")
