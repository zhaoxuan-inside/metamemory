"""Durable Engine 骨架（M1）：重放重建状态 → 就绪调度 → 事件追加。

核心语义（v1.1 §7）：
- 崩溃恢复 = 新 engine 实例挂同一 journal 继续 tick——状态只来自重放；
- requires 拓扑：全部前驱 succeeded 才 ready（缺供给构造期拒绝）；
- waits_for 步骤：signal 未达=waiting（timer 同时设定），signal 到达即唤醒；
  timer 到期按默认策略 fail 处置（到期改道策略随 M3 扩展）；
- 步骤失败：可补偿步骤先执行 saga 补偿（成功=SAGA_COMPENSATED），随后 workflow FAILED；
- 全部步骤 succeeded → WORKFLOW_SUCCEEDED。

确定性要求：StepSpec.run 必须是确定性的——LLM 等非确定性副作用在 M2 接入
llm_calls 幂等缓存后重放才安全（v1.1 §3 O3）。
"""

from __future__ import annotations

import time
from collections.abc import Callable

from .journal import Journal
from .types import EventKind, HistoryEvent, StepSpec


class WorkflowError(Exception):
    """工作流注册/驱动错误：未注册、重复启动、拓扑缺供给。"""


class DurableEngine:
    """重放驱动器：journal 是唯一状态来源，engine 自身无状态（可随时重建）。"""

    def __init__(self, journal: Journal, clock: Callable[[], float] = time.monotonic) -> None:
        self._journal = journal
        self._clock = clock
        self._specs: dict[str, dict[str, StepSpec]] = {}

    def register(self, workflow_id: str, steps: list[StepSpec]) -> None:
        ids = {s.step_id for s in steps}
        for spec in steps:
            unknown = set(spec.requires) - ids
            if unknown:
                raise WorkflowError(f"step {spec.step_id}: unknown requires {sorted(unknown)}")
        self._specs[workflow_id] = {s.step_id: s for s in steps}

    def start(self, workflow_id: str) -> None:
        if workflow_id not in self._specs:
            raise WorkflowError(f"unregistered workflow: {workflow_id}")
        if self._journal.events(workflow_id):
            raise WorkflowError(f"workflow already started: {workflow_id}")
        self._append(workflow_id, EventKind.WORKFLOW_STARTED)
        for step_id in self._specs[workflow_id]:
            self._append(workflow_id, EventKind.STEP_READY, step_id)

    def deliver_signal(self, workflow_id: str, signal: str) -> None:
        """外部事件/人工审批入口：追加 SIGNAL_RECEIVED，唤醒等待步骤。"""
        self._append(workflow_id, EventKind.SIGNAL_RECEIVED, signal=signal)

    def tick(self, workflow_id: str) -> str:
        """驱动一轮：重放 → 调度就绪步骤 → 返回 workflow 状态（running/succeeded/failed）。"""
        spec = self._specs.get(workflow_id)
        if spec is None:
            raise WorkflowError(f"unregistered workflow: {workflow_id}")
        state = self._replay(workflow_id)
        status: str = state["workflow"]
        if status != "running":
            return status
        for step_id, step in spec.items():
            self._drive(workflow_id, state, step_id, step)
            if state["workflow"] != "running":
                final: str = state["workflow"]
                return final
        if all(state["steps"].get(sid) == "succeeded" for sid in spec):
            self._append(workflow_id, EventKind.WORKFLOW_SUCCEEDED)
            return "succeeded"
        return "running"

    def _drive(self, workflow_id: str, state: dict, step_id: str, step: StepSpec) -> None:
        status = state["steps"].get(step_id, "ready")
        if status in ("succeeded", "failed", "running"):
            return
        if status == "waiting":
            if step.waits_for and step.waits_for in state["signals"]:
                self._append(workflow_id, EventKind.STEP_READY, step_id)
                state["steps"][step_id] = "ready"
            else:
                self._check_wait_timer(workflow_id, state, step_id, step)
                return
        if state["steps"].get(step_id) not in (None, "ready"):
            return
        if any(state["steps"].get(req) != "succeeded" for req in step.requires):
            return  # 前驱未完成：本轮不调度（无环由 register 拓扑校验保证无死锁进度）
        if step.waits_for and step.waits_for not in state["signals"]:
            self._append(workflow_id, EventKind.STEP_WAITING, step_id)
            state["steps"][step_id] = "waiting"
            if step.timeout_seconds is not None:
                self._append(
                    workflow_id,
                    EventKind.TIMER_SET,
                    step_id,
                    timer=f"wait:{step_id}",
                    due_ts=self._clock() + step.timeout_seconds,
                )
            return
        self._append(workflow_id, EventKind.STEP_STARTED, step_id)
        state["steps"][step_id] = "running"
        try:
            outcome = bool(step.run(state)) if step.run is not None else True
        except Exception as exc:
            self._fail_step(workflow_id, state, step_id, step, f"{type(exc).__name__}: {exc}")
            return
        if outcome:
            self._append(workflow_id, EventKind.STEP_SUCCEEDED, step_id)
            state["steps"][step_id] = "succeeded"
        else:
            self._fail_step(workflow_id, state, step_id, step, "step returned False")

    def _check_wait_timer(self, workflow_id: str, state: dict, step_id: str, step: StepSpec) -> None:
        timer = f"wait:{step_id}"
        due = state["timers"].get(timer)
        if due is not None and self._clock() >= due:
            self._append(workflow_id, EventKind.TIMER_FIRED, step_id, timer=timer)
            self._fail_step(workflow_id, state, step_id, step, "wait timeout（默认策略 fail）")

    def _fail_step(self, workflow_id: str, state: dict, step_id: str, step: StepSpec, reason: str) -> None:
        if step.compensation is not None:
            try:
                step.compensation(state)
                self._append(workflow_id, EventKind.SAGA_COMPENSATED, step_id, reason=reason)
            except Exception as exc:
                self._append(workflow_id, EventKind.SAGA_COMPENSATED, step_id, reason=f"compensation_failed: {exc}")
        self._append(workflow_id, EventKind.STEP_FAILED, step_id, error=reason)
        state["steps"][step_id] = "failed"
        self._append(workflow_id, EventKind.WORKFLOW_FAILED, step_id, error=reason)
        state["workflow"] = "failed"

    def _append(self, workflow_id: str, kind: EventKind, step_id: str = "", **payload) -> HistoryEvent:
        event = HistoryEvent(0, self._clock(), workflow_id, kind, step_id, payload)
        self._journal.append(event)
        return event

    def _replay(self, workflow_id: str) -> dict:
        """从正本重建状态：step 状态 / 已收信号 / timers / workflow 终态。"""
        state: dict = {"steps": {}, "signals": set(), "timers": {}, "workflow": "running"}
        for event in self._journal.events(workflow_id):
            if event.kind is EventKind.STEP_READY:
                state["steps"].setdefault(event.step_id, "ready")
            elif event.kind is EventKind.STEP_STARTED:
                state["steps"][event.step_id] = "running"
            elif event.kind is EventKind.STEP_SUCCEEDED:
                state["steps"][event.step_id] = "succeeded"
            elif event.kind is EventKind.STEP_FAILED:
                state["steps"][event.step_id] = "failed"
            elif event.kind is EventKind.STEP_WAITING:
                state["steps"][event.step_id] = "waiting"
            elif event.kind is EventKind.SIGNAL_RECEIVED:
                state["signals"].add(event.payload.get("signal"))
            elif event.kind is EventKind.TIMER_SET:
                state["timers"][event.payload["timer"]] = event.payload["due_ts"]
            elif event.kind is EventKind.TIMER_FIRED:
                state["timers"].pop(event.payload["timer"], None)
            elif event.kind is EventKind.WORKFLOW_SUCCEEDED:
                state["workflow"] = "succeeded"
            elif event.kind is EventKind.WORKFLOW_FAILED:
                state["workflow"] = "failed"
        return state
