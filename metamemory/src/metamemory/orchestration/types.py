"""编排层类型（M1 骨架）：事件溯源的最小类型面。

历史事件即正本：kind 覆盖 step/timer/signal/saga 四族；payload 只放可序列化
标量（PG 实现时落 JSON 列）。StepSpec 是确定性工作流定义（代码），不入 journal。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum


class EventKind(StrEnum):
    """历史事件族：workflow / step / timer / signal / saga。"""

    WORKFLOW_STARTED = "workflow.started"
    WORKFLOW_SUCCEEDED = "workflow.succeeded"
    WORKFLOW_FAILED = "workflow.failed"
    STEP_READY = "step.ready"
    STEP_STARTED = "step.started"
    STEP_SUCCEEDED = "step.succeeded"
    STEP_FAILED = "step.failed"
    STEP_WAITING = "step.waiting"
    SIGNAL_RECEIVED = "signal.received"
    TIMER_SET = "timer.set"
    TIMER_FIRED = "timer.fired"
    SAGA_COMPENSATED = "saga.compensated"


@dataclass(frozen=True)
class HistoryEvent:
    seq: int
    ts: float
    workflow_id: str
    kind: EventKind
    step_id: str = ""
    payload: dict = field(default_factory=dict)


@dataclass(frozen=True)
class StepSpec:
    """步骤定义（确定性代码）：requires 拓扑 + waits_for 信号等待 + 超时。

    run(state) -> bool（False=失败）或抛异常（=失败，异常文本入事件）；
    compensation 为 saga 补偿 callable（失败步骤执行后触发）。
    timeout 到期按 fail 处置（默认策略；到期改道策略随 M3 扩展）。
    """

    step_id: str
    requires: tuple[str, ...] = ()
    waits_for: str | None = None
    timeout_seconds: float | None = None
    run: Callable[[dict], bool] | None = None
    compensation: Callable[[dict], None] | None = None
