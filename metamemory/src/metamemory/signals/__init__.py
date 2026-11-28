"""信号框架（v1.1 §4，M1 骨架）：采集→加工→映射→动作链。

参考 vLLM Semantic Router 信号-决策架构，四个本质差异内建：
决策持久（hits 随 Decision 返回供留痕）、fail-closed 收紧内建（P3）、
脱敏落盘且 span 保位（actions）、配置为租户级版本化资产（后续 M1 收编）。

本包零仓库内依赖（纯 stdlib），作为平台底座被各层调用。
"""

from .actions import find_pii_spans, mask_spans
from .engine import Decision, DecisionRule, DecisionTable, tighten
from .types import (
    BEARER_TOKEN,
    CREDENTIAL_ASSIGN,
    PII_EMAIL,
    PII_PHONE_CN,
    KeywordSignal,
    KeywordSpec,
    SignalHit,
)

__all__ = [
    "Decision",
    "DecisionRule",
    "DecisionTable",
    "KeywordSignal",
    "KeywordSpec",
    "SignalHit",
    "tighten",
    "find_pii_spans",
    "mask_spans",
    "PII_EMAIL",
    "PII_PHONE_CN",
    "CREDENTIAL_ASSIGN",
    "BEARER_TOKEN",
]
