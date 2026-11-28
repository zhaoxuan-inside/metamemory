"""lite 内嵌执行器（I-009）：就绪调度/条件推进/检查点（进程内版本）。

M1 全量：可选 TaskJournal 挂钩——节点完成=原子落日志（task_steps 检查点），
崩溃重启后从日志重建游标续跑（任务零丢失）；可选租约认领（并发 worker 零双持）；
可选 notify 钩子——节点终态/任务终态即发布进度事件（三层通知之源）。
full 档替换为 PG SKIP LOCKED 派发 + 租约 + llm_calls 幂等缓存，接口签名不变。
节点状态机：ready → running → succeeded | failed | abstained | skipped | waiting。
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from copy import deepcopy
from typing import Any

from ..container.runner import run_step
from ..container.signature import unified_method
from .graph import Pipeline


class JsonLogicLite:
    """json-logic 求值子集：var/比较/逻辑门（条件边与 loop until 共用）。"""

    OPS = {
        "==": lambda a, b: a == b,
        "!=": lambda a, b: a != b,
        ">": lambda a, b: a > b,
        "<": lambda a, b: a < b,
        ">=": lambda a, b: a >= b,
        "<=": lambda a, b: a <= b,
    }

    def evaluate(self, rule: Any, data: dict) -> Any:
        if isinstance(rule, bool) or not isinstance(rule, dict):
            return rule
        if "var" in rule:
            return self._var(rule["var"], data)
        op, args = next(iter(rule.items()))
        values = [self.evaluate(a, data) for a in args] if isinstance(args, list) else [self.evaluate(args, data)]
        if op == "and":
            return all(values)
        if op == "or":
            return any(values)
        if op == "!":
            return not values[0]
        if op in self.OPS:
            return self.OPS[op](values[0], values[1])
        raise ValueError(f"不支持的条件算子: {op}")

    def _var(self, path: str, data: dict) -> Any:
        node: Any = data
        for key in str(path).lstrip("$. ").split("."):
            if isinstance(node, dict) and key:
                node = node.get(key)
            else:
                return None
        return node


class GraphExecutor:
    """图执行器：维护任务检查点（活跃节点集 = 任务游标），驱动节点到终态。

    journal（可选）：节点/任务终态写 task_steps/tasks（崩溃续跑与审计数据源）；
    notify（可选）：节点终态/任务终态回调（notify.ProgressBus 同构签名）；
    flow_provider（可选）：(name, version) → Pipeline，供崩溃后重建流程对象。
    """

    def __init__(self, registry=None, journal=None, notify=None, flow_provider=None) -> None:
        from ..registry.registry import REGISTRY

        self.registry = registry or REGISTRY
        self.logic = JsonLogicLite()
        self.review_queue: deque[dict] = deque(maxlen=2000)
        self.tasks: dict[str, dict] = {}
        self.journal = journal
        self.notify = notify
        self.flow_provider = flow_provider
        self._pipelines: dict[tuple[str, int], Pipeline] = {}

    # ---- 受理与恢复 ----

    def submit(
        self,
        pipeline: Pipeline,
        params: dict | None = None,
        task_id: str | None = None,
        tenant_id: str | None = None,
        idempotency_key: str | None = None,
        config_snapshot: dict | None = None,
    ) -> str:
        """受理入队；幂等键命中（同租户同键）返回原 task_id——不重复受理（_06 API-001）。"""
        from contextlib import nullcontext

        with self.journal.db.transaction() if self.journal is not None else nullcontext():
            accepted: str = self._submit(pipeline, params, task_id, tenant_id, idempotency_key, config_snapshot)
            return accepted

    def _submit(self, pipeline, params, task_id, tenant_id, idempotency_key, config_snapshot):
        if self.journal is not None and idempotency_key:
            existing = self.journal.find_idempotent_task(tenant_id or "", idempotency_key)
            if existing is not None:
                return existing
        config_snapshot = deepcopy(config_snapshot or {})
        config_snapshot.get("inference", {}).pop("api_key", None)
        config_snapshot.get("storage", {}).pop("postgres_dsn", None)
        config_snapshot.get("notify", {}).pop("webhook_secret", None)
        self._pipelines[(pipeline.name, pipeline.version)] = pipeline
        task_id = task_id or f"tsk_{uuid.uuid4().hex}"
        task = {
            "task_id": task_id,
            "pipeline": pipeline,
            "params": params or {},
            "status": "pending",
            "cursor": {pipeline.entry: "ready"},
            "outputs": {},
            "steps": {},
            "submitted_at": time.time(),
            "config_snapshot": deepcopy(config_snapshot or {}),
        }
        if self.journal is not None:
            journal_task_id = self.journal.create_task(
                task_id,
                tenant_id or "",
                pipeline.name,
                pipeline.version,
                params or {},
                deepcopy(config_snapshot or {}),
                pipeline.deadline_seconds,
                idempotency_key=idempotency_key,
            )
            if journal_task_id != task_id:  # 幂等命中（并发受理）：以日志记录为准
                self.tasks.pop(task_id, None)
                task_id = journal_task_id
        else:
            self.tasks[task_id] = task
        self._emit(task_id, "accepted", pipeline.entry, {"pipeline": pipeline.name})
        return task_id

    def _restore(self, task_id: str) -> bool:
        """崩溃恢复：从 task_steps 检查点重建任务（游标=各节点终态 + 推进后继）。"""
        if self.journal is None or self.flow_provider is None:
            return False
        record = self.journal.load_task(task_id)
        if record is None:
            return False
        pipeline = self._pipelines.get((record["pipeline"], record["pipeline_version"])) or self.flow_provider(
            record["pipeline"], record["pipeline_version"]
        )
        if pipeline is None:
            return False
        cursor: dict[str, str] = {}
        outputs: dict[str, dict] = {}
        steps: dict[str, dict] = {}
        for node_id, step in record["steps"].items():
            if node_id not in pipeline.nodes:
                continue
            outputs[node_id] = step["output"] or {}
            steps[node_id] = step["output"] or {}
            cursor[node_id] = step["status"]
        for node_id, status in list(cursor.items()):
            node = pipeline.nodes[node_id]
            if status == "succeeded":
                self._advance_cursor(
                    pipeline, cursor, node_id, outputs.get(node_id, {}), record["params"], include_defaults=True
                )
            elif status in ("running", "waiting"):
                cursor[node_id] = "ready"
            elif status == "abstained":  # 弃权只汇入 review/abstain/dead_letter（ADR-003）
                for edge in node.edges:
                    target = pipeline.nodes.get(edge.to_node)
                    if target is not None and target.node_class in ("review", "abstain", "dead_letter"):
                        cursor.setdefault(edge.to_node, "ready")
        cursor.setdefault(pipeline.entry, "ready")
        self.tasks[task_id] = {
            "task_id": task_id,
            "pipeline": pipeline,
            "params": record["params"],
            "status": record["status"],
            "submitted_at": record["submitted_at"],
            "config_snapshot": record["config_snapshot"],
            "cursor": cursor,
            "outputs": outputs,
            "steps": steps,
            "restored": True,
        }
        return True

    # ---- 主执行 ----

    @unified_method("engine.run_flow", 1, "orchestration")
    def run_flow(self, input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
        """I-009：执行任务至终态；任务不在内存时经日志恢复（崩溃续跑）。"""
        task_id = input["task_id"]
        if (self.journal is not None or task_id not in self.tasks) and not self._restore(task_id):
            evolution.fail("TASK_NOT_FOUND", f"任务不存在: {task_id}")
            return False
        task = self.tasks[task_id]
        if task["status"] in ("succeeded", "failed", "partial", "canceled"):
            output.update(
                {
                    "task_status": task["status"],
                    "cursor": task["cursor"],
                    "outputs": task["outputs"],
                    "steps": task["steps"],
                }
            )
            resumed: bool = task["status"] == "succeeded"
            return resumed
        owner = f"worker-{uuid.uuid4().hex[:8]}"
        if self.journal is not None and not self.journal.claim_task(task_id, owner):
            evolution.fail("TASK_LEASED", f"任务被其他 worker 持有: {task_id}")
            return False
        if self.journal is not None:
            # 租约获取后重读检查点，避免认领前观察到旧游标。
            self._restore(task_id)
            task = self.tasks[task_id]
        stop_heartbeat = threading.Event()

        def heartbeat():
            while not stop_heartbeat.wait(20):
                self.journal.renew_lease(task_id, owner)

        heart = threading.Thread(target=heartbeat, daemon=True) if self.journal is not None else None
        if heart is not None:
            heart.start()
        for node_id, state in list(task["cursor"].items()):
            if state == "waiting":
                task["cursor"][node_id] = "ready"
        task["status"] = "running"
        try:
            if self.journal is not None:
                guard = context.session.get("task_authorization")
                if context.session.get("credential_kind") == "task" and guard is None:
                    raise PermissionError("TASK_AUTHORITY_MISSING")
                with self.journal.db.fenced(task_id, owner, (lambda: guard(task, locked=True)) if guard else None):
                    self._drive(task, context, tenant, metrics, evolution)
            else:
                self._drive(task, context, tenant, metrics, evolution)
        except PermissionError:
            task["status"] = "failed"
            evolution.fail("TASK_AUTHORITY_INVALID", "任务授权已失效")
        finally:
            stop_heartbeat.set()
            if heart is not None:
                heart.join()
            if self.journal is not None:
                self.journal.release_lease(task_id, owner, task["status"])
        self._emit(task_id, task["status"], None, {"cursor": task["cursor"]})
        output.update(
            {
                "task_status": task["status"],
                "cursor": task["cursor"],
                "outputs": task["outputs"],
                "steps": task["steps"],
            }
        )
        driven: bool = task["status"] == "succeeded"
        return driven

    def _drive(self, task: dict, context, tenant, metrics, evolution) -> None:
        pipeline: Pipeline = task["pipeline"]
        while True:
            cancel = context.session.get("cancel_event")
            if cancel is not None and cancel.is_set():
                task["status"] = "waiting"
                return
            if any(state == "failed" for state in task["cursor"].values()):
                task["status"] = "failed"
                evolution.fail("NODE_FAILED", "流程节点失败，后继未执行")
                return
            if time.time() - task["submitted_at"] > pipeline.deadline_seconds:
                task["status"] = "failed"
                evolution.fail("TASK_DEADLINE", "流程超过任务截止时间")
                return
            ready = [nid for nid, state in task["cursor"].items() if state == "ready"]
            if not ready:
                waiting = any(state == "waiting" for state in task["cursor"].values())
                if waiting:
                    task["status"] = "waiting"
                elif any(state == "abstained" for state in task["cursor"].values()):
                    task["status"] = "partial"
                elif self._terminal_reached(task, pipeline):
                    task["status"] = "succeeded"
                else:
                    task["status"] = "partial"
                if metrics is not None and task["status"] in ("succeeded", "partial", "failed"):
                    metrics.mark("task_e2e_ms", round((time.time() - task.get("submitted_at", time.time())) * 1000, 1))
                    metrics.gauge(
                        "queue_depth",
                        sum(1 for t in self.tasks.values() if t["status"] in ("pending", "running", "waiting")),
                    )
                return
            node_id = ready[0]
            task["cursor"][node_id] = "running"
            node = pipeline.nodes[node_id]
            self._execute_node(task, node, context, tenant, metrics, evolution)

    def _terminal_reached(self, task: dict, pipeline: Pipeline) -> bool:
        return any(
            pipeline.nodes[nid].node_class == "terminal" and state == "succeeded"
            for nid, state in task["cursor"].items()
        )

    def _execute_node(self, task: dict, node, context, tenant, metrics, evolution) -> None:
        guard = context.session.get("task_authorization")
        if guard is not None:
            guard(task)
        handler = {
            "step": self._run_step_node,
            "switch": self._run_switch_node,
            "loop": self._run_loop_node,
            "fork": self._run_fork_node,
            "wait": self._run_wait_node,
            "subflow": self._run_subflow_node,
        }[node.node_type]
        handler(task, node, context, tenant, metrics, evolution)

    # ---- 节点终态：游标推进 + 检查点 + 通知（单一出口）----

    def _finish_node(
        self,
        task: dict,
        node,
        status: str,
        out: dict,
        abstain_reason: str | None = None,
        error: str | None = None,
        metrics=None,
    ) -> bool:
        from contextlib import nullcontext

        with self.journal.db.transaction() if self.journal is not None else nullcontext():
            task["cursor"][node.node_id] = status
            task["outputs"][node.node_id] = out
            task["steps"][node.node_id] = out
            if self.journal is not None:
                self.journal.record_step(
                    task["task_id"], node.node_id, node.node_type, node.step_name, status, out, abstain_reason, error
                )
            self._emit(task["task_id"], status, node.node_id, out)
        if status == "abstained":
            return self._advance_on_abstain(task, node)  # 弃权只汇入 review 类节点（ADR-003）
        if status == "succeeded":
            return self._advance(task, node, out, metrics=metrics)
        return True  # waiting：不推进后继

    def _advance(self, task: dict, node, out: dict, metrics=None) -> bool:
        self._advance_cursor(task["pipeline"], task["cursor"], node.node_id, out, task["params"], include_defaults=True)
        if metrics is not None and not self._activated_any(task, node):
            defaults = [e for e in node.edges if e.is_default]
            if defaults:
                metrics.counter("fw_default_path_total")
        return True

    def _advance_on_abstain(self, task: dict, node) -> bool:
        """abstain 后继不激活常规边，只允许汇入 review/abstain/dead_letter 类节点。"""
        for edge in node.edges:
            target = task["pipeline"].nodes.get(edge.to_node)
            if target is not None and target.node_class in ("review", "abstain", "dead_letter"):
                task["cursor"][edge.to_node] = "ready"
        return True

    def _advance_cursor(
        self, pipeline: Pipeline, cursor: dict, node_id: str, out: dict, params: dict, include_defaults: bool
    ) -> None:
        """按条件边推进后继（succeeded/failed 同语义；default 仅兜底激活）。"""
        node = pipeline.nodes[node_id]
        for edge in node.edges:
            if edge.is_default:
                continue
            if edge.when is None or self.logic.evaluate(edge.when, {"out": out, "params": params}):
                cursor.setdefault(edge.to_node, "ready")
        if include_defaults and not any(cursor.get(e.to_node) == "ready" for e in node.edges if not e.is_default):
            for edge in node.edges:
                if edge.is_default:
                    cursor.setdefault(edge.to_node, "ready")

    def _run_step_node(self, task: dict, node, context, tenant, metrics, evolution) -> bool:
        if node.step_name is None:  # review/terminal 汇聚节点（无业务逻辑）
            sink = {"sink": node.node_id, "node_class": node.node_class}
            return self._finish_node(task, node, "succeeded", sink)
        upstream: dict = {}
        for node_out in task["outputs"].values():
            if isinstance(node_out, dict):
                upstream.update(node_out)
        spec = {
            "step_name": node.step_name,
            "step_version": node.step_version,
            "input_map": {**task["params"], **upstream},
            "contract": node.config.get("contract"),
            "policy_config": node.config.get("error_policy"),
        }
        guard = context.session.get("task_authorization")
        if guard is not None:
            guard(task, input_map=spec["input_map"])
        context.session["task_input"] = spec["input_map"]
        out: dict = {}
        ok = run_step(spec, out, context, tenant, metrics, evolution)
        if out.get("status") in ("abstained", "review"):  # 节点级弃权（Undecidable / 全量不可判）
            refs = out.get("review_refs") or [{"reason": out.get("abstain_reason")}]
            for ref in refs:
                self.review_queue.append({"task_node": node.node_id, **ref})
                self._persist_review(task, node, ref)
            if metrics is not None:
                metrics.counter("fw_abstain_total")
            return self._finish_node(
                task,
                node,
                "abstained",
                out,
                abstain_reason=out.get("abstain_reason") or "CONTRACT_REVIEW",
                metrics=metrics,
            )
        for ref in out.get("review_refs") or []:
            self.review_queue.append({"task_node": node.node_id, **ref})
            self._persist_review(task, node, ref)
        return self._finish_node(
            task,
            node,
            "succeeded" if ok else "failed",
            out,
            error=None if ok else (evolution.reason_code if evolution else None),
            metrics=metrics,
        )

    def _persist_review(self, task: dict, node, ref: dict) -> None:
        """复核条目落持久表（内存 deque 仅进程内视图；跨进程/重启依赖此行）。"""
        if self.journal is None or not hasattr(self.journal, "record_review"):
            return
        reason = ref.get("reason") or ref.get("abstain_reason") or ref.get("error") or "REVIEW"
        self.journal.record_review(
            tenant_id=task.get("tenant_id") or "",
            task_id=task.get("id") or "",
            node_id=node.node_id,
            reason_code=str(reason),
            payload={"task_node": node.node_id, **ref},
        )

    def _activated_any(self, task: dict, node) -> bool:
        return any(task["cursor"].get(e.to_node) == "ready" for e in node.edges if not e.is_default)

    def _run_switch_node(self, task: dict, node, context, tenant, metrics, evolution) -> bool:
        out = task["outputs"].get(_upstream(node), {})
        self._advance(task, node, out, metrics=metrics)
        task["cursor"][node.node_id] = "succeeded"
        if self.journal is not None:
            self.journal.record_step(task["task_id"], node.node_id, node.node_type, None, "succeeded", out)
        self._emit(task["task_id"], "succeeded", node.node_id, out)
        return True

    def _input_view(self, task: dict) -> dict:
        values = dict(task["params"])
        for result in task["outputs"].values():
            values.update(result)
        return values

    def _run_loop_node(self, task: dict, node, context, tenant, metrics, evolution) -> bool:
        max_iterations = int(node.config["max_iterations"])
        previous = task["outputs"].get(node.node_id, {})
        values = {**self._input_view(task), **previous.get("body_output", {})}
        for iteration in range(previous.get("iterations", 0), max_iterations):
            ok, body_out = self._run_body(node, values, context, tenant, metrics, evolution)
            out = {"iterations": iteration + 1, "body_output": body_out}
            if not ok:
                return self._finish_node(task, node, "failed", out, error="LOOP_BODY_FAILED")
            if self.logic.evaluate(node.config["until"], {"out": body_out, "params": task["params"]}):
                return self._finish_node(task, node, "succeeded", out)
            values.update(body_out)
            task["outputs"][node.node_id] = out
            if self.journal is not None:
                self.journal.record_step(
                    task["task_id"], node.node_id, "loop", None, "running", out, iteration=iteration + 1
                )
        evolution.fail("LOOP_LIMIT", "循环达到上限但结束条件未满足")
        return self._finish_node(task, node, "failed", previous, error="LOOP_LIMIT")

    def _run_body(self, node, values, context, tenant, metrics, evolution):
        output = {}
        for step_name in node.config["body"]:
            result = {}
            ok = run_step(
                {"step_name": step_name, "input_map": {**values, **output}}, result, context, tenant, metrics, evolution
            )
            output.update(result)
            if not ok or result.get("status") in ("abstained", "review"):
                return False, output
        return True, output

    def _run_fork_node(self, task: dict, node, context, tenant, metrics, evolution) -> bool:
        items = node.config.get("from_items") or []
        join_policy = node.config.get("join", "all")
        results = [self._run_body_one(task, node, item, context, tenant, metrics, evolution) for item in items]
        if join_policy == "all":
            ok = all(results)
        elif join_policy == "any":
            ok = any(results)
        elif join_policy == "quorum":
            ok = sum(results) >= int(node.config["quorum"])
        else:
            return self._finish_node(task, node, "failed", {}, error="INVALID_JOIN_POLICY")
        # 节点级状态机无 partial（task_steps CHECK）：fork 未全成 = failed（产物保留供复核）
        return self._finish_node(
            task,
            node,
            "succeeded" if ok else "failed",
            {"fork_ok": ok, "results": results},
            error=None if ok else "FORK_JOIN_NOT_MET",
        )

    def _run_body_one(self, task, node, item, context, tenant, metrics, evolution) -> bool:
        ok, result = self._run_body(node, {**self._input_view(task), "item": item}, context, tenant, metrics, evolution)
        stepped: bool = bool(ok)
        return stepped

    def _run_wait_node(self, task: dict, node, context, tenant, metrics, evolution) -> bool:
        timeout = node.config.get("timeout_seconds")
        if task["params"].get("events", {}).get(node.node_id):
            return self._finish_node(task, node, "succeeded", {"wait": "received"})
        out = task["outputs"].get(node.node_id) or {"waiting_since": time.time()}
        if timeout is not None and time.time() - out["waiting_since"] >= timeout:
            evolution.fail("WAIT_TIMEOUT", f"{node.node_id}: 等待事件超时")
            return self._finish_node(task, node, "failed", out, error="WAIT_TIMEOUT")
        if timeout is None:
            evolution.fail("WAIT_NO_TIMEOUT", f"{node.node_id}: wait 必有超时（防孤儿）")
            return self._finish_node(task, node, "failed", out, error="WAIT_NO_TIMEOUT")
        # waiting：挂起待事件，不推进后继（唤醒后从本节点续跑）；检查点照记
        task["cursor"][node.node_id] = "waiting"
        task["outputs"][node.node_id] = out
        if self.journal is not None:
            self.journal.record_step(task["task_id"], node.node_id, node.node_type, node.step_name, "waiting", out)
        self._emit(task["task_id"], "waiting", node.node_id, out)
        return False

    def _run_subflow_node(self, task: dict, node, context, tenant, metrics, evolution) -> bool:
        spec = node.config["subflow"]
        sub = (
            spec
            if isinstance(spec, Pipeline)
            else (self.flow_provider(spec["name"], spec["version"]) if self.flow_provider else None)
        )
        if sub is None:
            return self._finish_node(task, node, "failed", {}, error="SUBFLOW_VERSION_MISSING")
        sub_task = task["outputs"].get(node.node_id, {}).get("sub_task_id")
        if sub_task is None:
            sub_task = self.submit(
                sub, task["params"], tenant_id=tenant.tenant_id, config_snapshot=task.get("config_snapshot")
            )
            self._finish_node(task, node, "waiting", {"sub_task_id": sub_task})
        result: dict = {}
        ok = self.run_flow({"task_id": sub_task}, result, context, tenant, metrics, evolution)
        result["sub_task_id"] = sub_task
        state = "succeeded" if ok else ("waiting" if result.get("task_status") == "waiting" else "failed")
        return self._finish_node(task, node, state, result)

    # ---- 通知 ----

    def _emit(self, task_id: str, status: str, node_id: str | None, payload: dict) -> None:
        if self.notify is None:
            return
        self.notify.progress(
            {"task_id": task_id, "status": status, "node_id": node_id, **({"payload": payload} if payload else {})}
        )


def _upstream(node) -> str:
    upstream: str = node.config.get("upstream", "")
    return upstream
