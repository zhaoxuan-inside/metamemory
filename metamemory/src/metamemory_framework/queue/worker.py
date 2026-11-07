"""任务 worker（受理 202 语义的执行侧）：认领→续租→驱动→释放循环。

lite 单容器 = 单 worker 线程；full 档 = 多进程 worker（PG SKIP LOCKED 派发，接口同构）。
崩溃恢复内建于 run_flow（journal 检查点续跑），worker 只负责认领与心跳。
"""
from __future__ import annotations

import threading
import time
import traceback


class TaskWorker(threading.Thread):
    """后台任务循环：incomplete_tasks → claim → run_flow（异常不致命，记死信继续）。"""

    def __init__(self, engine, journal, context_factory=None, outbox=None,
                 exporter=None, schedules: list | None = None, flows: dict | None = None,
                 audit=None, interval_seconds: float = 0.5,
                 sweep_interval_seconds: int = 60) -> None:
        super().__init__(daemon=True, name="metamemory-task-worker")
        self.engine = engine
        self.journal = journal
        self.context_factory = context_factory  # (record) → (Context, TenantCtx)；完整依赖
        self.outbox = outbox  # advance 兜底投递面（NotifyFanout 的落库路）
        self.exporter = exporter  # OTel OTLP 导出器（None=关闭）
        self.schedules = schedules or []  # [{name, pipeline, interval_minutes}]
        self.flows = flows or {}  # 定时任务可提交流程表
        self.audit = audit  # 审计链（schedule.fire 留痕）
        self.interval_seconds = interval_seconds
        self.sweep_interval_seconds = sweep_interval_seconds
        self._stop = threading.Event()
        self.last_error: str | None = None
        self._last_sweep = 0.0
        self._last_schedule_check = 0.0

    def run(self) -> None:
        from ..container.types import Context, Evolution
        from ..observe.metrics import MetricsImpl
        from ..security.context import make_tenant

        while not self._stop.is_set():
            try:
                task_ids = self.journal.incomplete_tasks(limit=10)
                for task_id in task_ids:
                    if self._stop.is_set():
                        return
                    record = self.journal.load_task(task_id)
                    if record is None:
                        continue
                    if self.context_factory is not None:
                        context, tenant = self.context_factory(record)
                    else:
                        context = Context(config=record.get("config_snapshot") or {})
                        tenant = make_tenant(record.get("tenant_id") or "t_system",
                                             record.get("tenant_id") or "d_system", "worker")
                    ok = self.engine.run_flow({"task_id": task_id}, {}, context, tenant,
                                              MetricsImpl(), Evolution())
                    if not ok:
                        self.journal.touch_task(task_id)  # partial/waiting：下轮再续
                self._periodic()
            except Exception as exc:  # worker 循环不死（显式记录，观测面可见）
                self.last_error = f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
            self._stop.wait(self.interval_seconds)

    def _periodic(self) -> None:
        """周期面：advance outbox 兜底投递（至少一次）+ 意图到期扫描（退出发现索引）。"""
        import time as _time

        now = _time.time()
        if self.outbox is not None and self.outbox.pending():
            self.outbox.drain(lambda event: None)  # lite 单容器：推进即标记（无外部等待者）
        if self.exporter is not None:
            self.exporter.flush()
        if self.schedules and now - self._last_schedule_check >= 30:
            self._last_schedule_check = now
            self._run_due_schedules(now)
        if now - self._last_sweep < self.sweep_interval_seconds:
            return
        self._last_sweep = now
        from ..container.types import Context, Evolution
        from ..observe.metrics import MetricsImpl
        from ..security.context import make_tenant

        tenant = make_tenant("t_system", "d_system", "worker")
        context = Context(config={})
        try:
            from importlib import import_module

            intents = import_module("metamemory.protocol.intents")
            intents.intent_sweep_expiry({}, {}, context, tenant, MetricsImpl(), Evolution())
        except Exception as exc:  # 扫描失败不致命（下轮再扫）
            self.last_error = f"sweep: {type(exc).__name__}: {exc}"

    def _run_due_schedules(self, now: float) -> None:
        """定时任务（schedules lite）：kv 断点判到期 → 提交流程（系统租户）→ 记断点+审计。"""
        from ..container.types import Context, Evolution
        from ..observe.metrics import MetricsImpl
        from ..security.context import make_tenant

        for job in self.schedules:
            name = job.get("name", "")
            pipeline_name = job.get("pipeline", "")
            interval = max(1, int(job.get("interval_minutes", 60))) * 60
            key = f"schedule.{name}.last_run"
            rows = self.journal.db.query("SELECT value FROM kv_counters WHERE name=?", (key,))
            last_run = float(rows[0]["value"]) if rows else 0.0
            if now - last_run < interval:
                continue
            pipeline = self.flows.get(pipeline_name)
            if pipeline is None:
                self.last_error = f"schedule {name}: 流程不存在 {pipeline_name}"
                continue
            tenant = make_tenant("t_system", "d_system", "scheduler")
            context = Context(config={})
            task_id = self.engine.submit(pipeline, params={}, tenant_id=tenant.tenant_id)
            self.engine.run_flow({"task_id": task_id}, {}, context, tenant, MetricsImpl(), Evolution())
            self.journal.db.execute(
                "INSERT INTO kv_counters(name, value) VALUES(?,?)"
                " ON CONFLICT(name) DO UPDATE SET value=excluded.value", (key, now))
            if self.audit is not None:
                self.audit.append("scheduler", "schedule.fire", name,
                                  tenant_id="t_system", detail={"task_id": task_id})

    def stop(self) -> None:
        self._stop.set()
