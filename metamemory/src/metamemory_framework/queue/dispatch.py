"""任务派发与检查点持久化（T-024）：SQLite 任务日志 + 租约派发 + 崩溃续跑。

任务零丢失（受理入库即日志）；节点完成=原子提交（输出+状态推进+后继激活同事务）；
进程重启后从 task_steps 检查点重建游标续跑（幂等重放不重复付费——LLM 调用另经
llm_calls 缓存）。full 档替换为 PG SKIP LOCKED，接口不变（I-009 full 档语义）。
infra 技术动作（豁免五段）。
"""

from __future__ import annotations

import time
from datetime import datetime

from ..stores.sqlite_impl import _dump, _load

_NOW = lambda: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())  # noqa: E731


class SqliteTaskJournal:
    """任务检查点日志：tasks/task_steps 表的写读面（lite 真源；full 档同表 PG 实现）。"""

    def __init__(self, db) -> None:
        self.db = db

    def create_task(
        self,
        task_id: str,
        tenant_id: str,
        pipeline: str,
        pipeline_version: int,
        params: dict,
        config_snapshot: dict,
        deadline_seconds: int | None = None,
        idempotency_key: str | None = None,
    ) -> str:
        """任务落日志；幂等键冲突时返回既有 task_id（_06：重复受理返回原 task_id）。"""
        with self.db.transaction() as conn:
            if idempotency_key:
                row = conn.execute(
                    "SELECT id FROM tasks WHERE tenant_id=? AND idempotency_key=?", (tenant_id, idempotency_key)
                ).fetchone()
                if row is not None:
                    claimed: str = row["id"]
                    return claimed
            conn.execute(
                (
                    "INSERT INTO tasks(id, tenant_id, pipeline, pipeline_version, status, idempotency_key, "
                    "params, config_snapshot, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
                ),
                (
                    task_id,
                    tenant_id,
                    pipeline,
                    pipeline_version,
                    "pending",
                    idempotency_key,
                    _dump(params),
                    _dump(config_snapshot),
                    _NOW(),
                    _NOW(),
                ),
            )
        return task_id

    def record_step(
        self,
        task_id: str,
        node_id: str,
        node_type: str,
        step_name: str | None,
        status: str,
        output: dict,
        abstain_reason: str | None = None,
        error: str | None = None,
        iteration: int | None = None,
    ) -> None:
        """节点终态落日志（abstain 一等：abstain_reason 必填约束由库 CHECK 兜底）。"""
        self.db.execute(
            (
                "INSERT INTO task_steps(task_id, node_id, node_type, step_name, status, "
                "attempts, abstain_reason, error, output, iteration, started_at, finished_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(task_id,node_id,iteration) DO UPDATE SET "
                "status=excluded.status,attempts=task_steps.attempts+1,abstain_reason=excluded.abstain_reason,"
                "error=excluded.error,output=excluded.output,finished_at=excluded.finished_at"
            ),
            (
                task_id,
                node_id,
                node_type,
                step_name,
                status,
                1,
                abstain_reason if abstain_reason else None,
                error,
                _dump(output),
                iteration if iteration is not None else -1,
                _NOW(),
                _NOW(),
            ),
        )
        self.touch_task(task_id)

    def record_review(self, tenant_id: str, task_id: str, node_id: str, reason_code: str, payload: dict) -> None:
        """复核队列持久化（chg-014：表已建而运行时从未写，内存 deque 跨进程不可见）。

        reason_code 为空/'unknown' → 'REVIEW' 兜底（CHECK 兜底语义；原始原因进 payload）。
        与 record_step 同一事务语境（外层任务事务）。
        """
        code = reason_code if reason_code and reason_code != "unknown" else "REVIEW"
        self.db.execute(
            (
                "INSERT INTO pipeline_review_queue(tenant_id,task_id,node_id,reason_code,payload,"
                "retry_state,created_at) VALUES(?,?,?,?,?, 'pending', ?)"
            ),
            (tenant_id, task_id, node_id, code, _dump(payload), _NOW()),
        )

    def find_idempotent_task(self, tenant_id: str, idempotency_key: str) -> str | None:
        rows = self.db.query(
            "SELECT id FROM tasks WHERE tenant_id=? AND idempotency_key=?", (tenant_id, idempotency_key)
        )
        return rows[0]["id"] if rows else None

    def set_task_status(self, task_id: str, status: str) -> None:
        self.db.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, _NOW(), task_id))

    def touch_task(self, task_id: str) -> None:
        self.db.execute("UPDATE tasks SET updated_at=? WHERE id=?", (_NOW(), task_id))

    def load_task(self, task_id: str) -> dict | None:
        rows = self.db.query("SELECT * FROM tasks WHERE id=?", (task_id,))
        if not rows:
            return None
        row = rows[0]
        steps = {}
        for step in self.db.query("SELECT * FROM task_steps WHERE task_id=? ORDER BY id", (task_id,)):
            steps[step["node_id"]] = {
                "status": step["status"],
                "output": _load(step["output"], {}),
                "abstain_reason": step["abstain_reason"],
                "error": step["error"],
            }
        return {
            "task_id": row["id"],
            "tenant_id": row["tenant_id"],
            "pipeline": row["pipeline"],
            "submitted_at": datetime.fromisoformat(row["created_at"]).timestamp(),
            "pipeline_version": row["pipeline_version"],
            "status": row["status"],
            "params": _load(row["params"], {}),
            "config_snapshot": _load(row["config_snapshot"], {}),
            "steps": steps,
        }

    def incomplete_tasks(self, limit: int = 50) -> list[dict]:
        """待续跑任务：状态未到终态的（崩溃恢复入口）。

        派发顺序 = priority, updated_at（chg-014：priority 列此前声明却未参与排序，修复）。
        """
        rows = self.db.query(
            (
                "SELECT id FROM tasks WHERE status IN ('pending','running','waiting') AND "
                "(lease_expires_at IS NULL OR lease_expires_at<=?) ORDER BY priority, updated_at LIMIT ?"
            ),
            (time.time(), limit),
        )
        return [r["id"] for r in rows]

    def review_queue(self, limit: int = 50) -> list[dict]:
        """人裁汇口：abstained/failed 节点的复核队列视图（ADR-003）。"""
        rows = self.db.query(
            (
                "SELECT task_id, node_id, step_name, abstain_reason, error FROM task_steps WHERE status "
                "IN ('abstained','failed') ORDER BY id DESC LIMIT ?"
            ),
            (limit,),
        )
        return [dict(row) for row in rows]

    def claim_task(self, task_id: str, owner: str, lease_seconds: int = 90) -> bool:
        """租约认领（CAS）：仅 pending 或租约过期任务可认领（并发双 worker 零双持）。"""
        now = time.time()
        with self.db.transaction() as conn:
            row = conn.execute(
                self.db.for_update(
                    "SELECT status, lease_owner, lease_expires_at FROM tasks WHERE id=?", skip_locked=True
                ),
                (task_id,),
            ).fetchone()
            if row is None:
                return False
            if row["status"] not in ("pending", "running", "waiting"):
                return False
            if row["lease_expires_at"] is not None and row["lease_expires_at"] > now and row["lease_owner"] != owner:
                return False
            conn.execute(
                "UPDATE tasks SET status='running', lease_owner=?, lease_expires_at=?, updated_at=? WHERE id=?",
                (owner, now + lease_seconds, _NOW(), task_id),
            )
        return True

    def renew_lease(self, task_id: str, owner: str, lease_seconds: int = 90) -> bool:
        """worker 心跳续租。"""
        cur = self.db.execute(
            ("UPDATE tasks SET lease_expires_at=?, updated_at=? WHERE id=? AND lease_owner=? AND lease_expires_at>?"),
            (time.time() + lease_seconds, _NOW(), task_id, owner, time.time()),
        )
        return bool(cur.rowcount)

    def release_lease(self, task_id: str, owner: str, status: str) -> None:
        self.db.execute(
            (
                "UPDATE tasks SET status=?, lease_owner=NULL, lease_expires_at=NULL, updated_at=? WHERE "
                "id=? AND lease_owner=?"
            ),
            (status, _NOW(), task_id, owner),
        )
