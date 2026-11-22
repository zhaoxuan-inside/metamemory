"""任务 worker（受理 202 语义的执行侧）：认领→续租→驱动→释放循环。

lite 单容器 = 单 worker 线程；full 档 = 多进程 worker（PG SKIP LOCKED 派发，接口同构）。
崩溃恢复内建于 run_flow（journal 检查点续跑），worker 只负责认领与心跳。
"""

from __future__ import annotations

import threading
import traceback


class TaskWorker(threading.Thread):
    """后台任务循环：incomplete_tasks → claim → run_flow（异常不致命，记死信继续）。"""

    def __init__(
        self,
        engine,
        journal,
        context_factory=None,
        outbox=None,
        exporter=None,
        schedules: list | None = None,
        flows: dict | None = None,
        audit=None,
        interval_seconds: float = 0.5,
        sweep_interval_seconds: int = 60,
        progress=None,
        webhook=None,
        maintenance=None,
        metrics=None,
        export_interval_seconds: int = 30,
        identity_provider=None,
    ) -> None:
        super().__init__(daemon=True, name="metamemory-task-worker")
        from ..observe.metrics import MetricsImpl

        self.metrics = metrics if metrics is not None else MetricsImpl()
        self.progress = progress
        self.webhook = webhook
        self.maintenance = maintenance
        self.export_interval_seconds = export_interval_seconds
        self._last_export = 0.0
        self.engine = engine
        self.journal = journal
        self.identity_provider = identity_provider
        self.context_factory = context_factory  # (record) → (Context, TenantCtx)；完整依赖
        self.outbox = outbox  # advance 兜底投递面（NotifyFanout 的落库路）
        self.exporter = exporter  # OTel OTLP 导出器（None=关闭）
        self.schedules = schedules or []  # [{name, pipeline, interval_minutes}]
        self.flows = flows or {}  # 定时任务可提交流程表
        self.audit = audit  # 审计链（schedule.fire 留痕）
        self.interval_seconds = interval_seconds
        self.sweep_interval_seconds = sweep_interval_seconds
        self._stop_event = threading.Event()
        self.last_error: str | None = None
        self._last_sweep = 0.0
        self._last_schedule_check = 0.0
        import uuid

        self.worker_id = uuid.uuid4().hex

    def run(self) -> None:
        heart = threading.Thread(target=self._heartbeat, daemon=True)
        heart.start()
        try:
            self._run_tasks()
        finally:
            self._stop_event.set()
            heart.join(timeout=5)
            self.journal.db.execute("DELETE FROM kv_counters WHERE name=?", (f"worker.heartbeat.{self.worker_id}",))

    def _heartbeat(self) -> None:
        import time

        while not self._stop_event.is_set():
            try:
                self.journal.db.execute(
                    (
                        "INSERT INTO kv_counters(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET "
                        "value=excluded.value"
                    ),
                    (f"worker.heartbeat.{self.worker_id}", time.time()),
                )
            except Exception as exc:
                self.last_error = f"heartbeat: {exc}"
            self._stop_event.wait(20)

    def _run_tasks(self) -> None:
        while not self._stop_event.is_set():
            try:
                task_ids = self.journal.incomplete_tasks(limit=10)
                for task_id in task_ids:
                    if self._stop_event.is_set():
                        return
                    self._process_task(task_id)
                self._periodic()
            except Exception as exc:  # worker 循环不死（显式记录，观测面可见）
                self.last_error = f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
            self._stop_event.wait(self.interval_seconds)

    def _process_task(self, task_id):
        import time

        from ..container.types import Context, Evolution
        from ..security.context import make_tenant

        record = self.journal.load_task(task_id)
        if record is None:
            return
        try:
            if self.context_factory is not None:
                context, tenant = self.context_factory(record)
            else:
                context = Context(config=record.get("config_snapshot") or {})
                tenant = make_tenant(
                    record.get("tenant_id") or "t_system", record.get("tenant_id") or "d_system", "worker"
                )
            from ..security.context import set_tenant

            set_tenant(tenant)  # RLS（chg-011 R4）：worker 线程同样需要 contextvar 租户上下文
            context.session["cancel_event"] = self._stop_event
            self.engine.run_flow({"task_id": task_id}, {}, context, tenant, self.metrics, Evolution())
        except PermissionError:
            # CAS preserves a concurrent cancel/completion and a live foreign lease.
            self.last_error = "TASK_AUTHORITY_INVALID"
            self.journal.db.execute(
                "UPDATE tasks SET status='failed' WHERE id=? AND status IN ('pending','running','waiting') "
                "AND (lease_expires_at IS NULL OR lease_expires_at<=?)",
                (task_id, time.time()),
            )
        except Exception as exc:
            self.last_error = type(exc).__name__
            traceback.print_exc()
        finally:
            self.engine.tasks.pop(task_id, None)
        self.journal.touch_task(task_id)

    def _periodic(self) -> None:
        """周期面：advance outbox 兜底投递（至少一次）+ 意图到期扫描（退出发现索引）。"""
        import time as _time

        now = _time.time()
        if self.outbox is not None and self.outbox.pending():
            if self.progress is not None:
                self.outbox.drain(self.progress.progress)  # 重放到真实进度总线，成功后才确认
        if self.webhook is not None:
            self.webhook.deliver_pending()
        if self.exporter is not None and now - self._last_export >= self.export_interval_seconds:
            self.exporter.flush()
            self._last_export = now
        if self.schedules and now - self._last_schedule_check >= 30:
            self._last_schedule_check = now
            self._run_due_schedules(now)
        if now - self._last_sweep < self.sweep_interval_seconds:
            return
        self._last_sweep = now
        if self.maintenance is not None:
            self.maintenance()

    def _run_due_schedules(self, now: float) -> None:
        """定时任务（schedules lite）：kv 断点判到期 → 提交流程（系统租户）→ 记断点+审计。"""
        for job in self.schedules:
            with self.journal.db.transaction():
                self._fire_schedule(job, now)

    def _fire_schedule(self, job, now):
        name = job.get("name", "")
        pipeline_name = job.get("pipeline", "")
        interval = max(1, int(job.get("interval_minutes", 60))) * 60
        key = f"schedule.{name}.last_run"
        rows = self.journal.db.query("SELECT value FROM kv_counters WHERE name=?", (key,))
        last_run = float(rows[0]["value"]) if rows else 0.0
        if now - last_run < interval:
            return
        pipeline = self.flows.get(pipeline_name)
        if pipeline is None:
            self.last_error = f"schedule {name}: 流程不存在 {pipeline_name}"
            return
        identity = self.identity_provider(job.get("credential_id", "")) if self.identity_provider else None
        if identity is None or not identity.get("owner_actor"):
            self.last_error = f"schedule {name}: a live owner credential is required"
            return
        if any(job.get(k, identity[k]) != identity[k] for k in ("tenant_id", "domain_id")):
            self.last_error = f"schedule {name}: credential does not match configured workspace"
            return
        tenant_id = identity["tenant_id"]
        params = {"_identity": identity}
        task_id = self.engine.submit(pipeline, params=params, tenant_id=tenant_id)
        # 调度只受理，worker 主循环用完整 context_factory 执行。
        self.journal.db.execute(
            ("INSERT INTO kv_counters(name, value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value"),
            (key, now),
        )
        if self.audit is not None:
            self.audit.append("scheduler", "schedule.fire", name, tenant_id=tenant_id, detail={"task_id": task_id})

    def stop(self) -> None:
        self._stop_event.set()
