"""信号框架·加工与映射（M1 骨架）：AND/OR 组合、优先级消解、fail-closed 收敛。

P3 内建：有效置信 = min(规则基线, 全部 security 命中的置信)——安全类信号只能收紧；
下游只允许经 tighten() 进一步降低，框架不提供任何放宽入口（差异②）。
命中明细随 Decision 返回（差异①：决策持久，供 journal/审计留痕与评测回放）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .types import SignalHit


@dataclass(frozen=True)
class DecisionRule:
    """决策规则：AND=提精度（require_all 全命中），OR=提召回（require_any 任一命中）。"""

    name: str
    require_all: tuple[str, ...] = ()
    require_any: tuple[str, ...] = ()
    priority: int = 0
    actions: tuple[str, ...] = ()
    base_confidence: float = 1.0
    is_default: bool = False


@dataclass(frozen=True)
class Decision:
    """一次决策：命中规则 + 有效置信 + 全部信号命中（留痕正本）。"""

    rule: str
    actions: tuple[str, ...]
    confidence: float
    hits: dict = field(default_factory=dict)

    def tighten(self, floor: float) -> Decision:
        """下游显式收紧：只能降低；试图放宽返回原值（P3）。"""
        return Decision(self.rule, self.actions, min(self.confidence, floor), self.hits)


class DecisionTable:
    """规则表：按 priority 降序消解，首个匹配生效；无命中落 default（缺省兜底）。"""

    def __init__(self, rules: list[DecisionRule]) -> None:
        defaults = [r for r in rules if r.is_default]
        if len(defaults) > 1:
            raise ValueError("decision table allows at most one default rule")
        self._rules = sorted((r for r in rules if not r.is_default), key=lambda r: -r.priority)
        self._default = defaults[0] if defaults else None

    @property
    def default_rule(self) -> DecisionRule | None:
        return self._default

    def resolve(self, hits: list[SignalHit]) -> Decision:
        by_id = {h.signal_id: h for h in hits}
        matched: DecisionRule | None = None
        for rule in self._rules:
            all_ok = all(i in by_id and by_id[i].hit for i in rule.require_all)
            any_ok = (not rule.require_any) or any(
                i in by_id and by_id[i].hit for i in rule.require_any
            )
            if all_ok and any_ok:
                matched = rule
                break
        if matched is None:
            matched = self._default
        if matched is None:
            matched = DecisionRule(name="__no_rule__")
        confidences = [matched.base_confidence]
        confidences += [h.confidence for h in hits if h.hit and h.security]
        fired = {h.signal_id: h for h in hits if h.hit}
        return Decision(matched.name, matched.actions, min(confidences), fired)


def tighten(confidence: float, floor: float) -> float:
    """下游收紧入口：只能降低置信度（P3 fail-closed 的数值面）。"""
    return min(confidence, floor)
