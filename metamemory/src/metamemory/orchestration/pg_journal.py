"""PG Journal 槽位实现（M1）：orchestration_events 追加表，接口与 InMemoryJournal 同构。

seq 由 bigserial 全局单调分配（重放确定性依赖此序）；DDL 幂等自建，
迁移收编进 migrations/ 随 M2 完成。骨架期每操作独立连接（简单正确），
连接池随 M2 stores 槽位整合。
"""

from __future__ import annotations

import json

import psycopg
from psycopg.rows import dict_row

from .types import EventKind, HistoryEvent


class PgJournal:
    """Journal 协议的 PostgreSQL 实现：append-only 正本，重放按 seq 有序。"""

    def __init__(self, conninfo: str, table: str = "orchestration_events") -> None:
        self._conninfo = conninfo
        self._table = table
        self._ensure_table()

    def _ensure_table(self) -> None:
        with psycopg.connect(self._conninfo, autocommit=True) as conn:
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {self._table} ("
                "seq bigserial PRIMARY KEY, "
                "ts double precision NOT NULL, "
                "workflow_id text NOT NULL, "
                "kind text NOT NULL, "
                "step_id text NOT NULL DEFAULT '', "
                "payload jsonb NOT NULL DEFAULT '{}'::jsonb)"
            )

    def append(self, event: HistoryEvent) -> int:
        with psycopg.connect(self._conninfo) as conn:
            row = conn.execute(
                f"INSERT INTO {self._table} (ts, workflow_id, kind, step_id, payload) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING seq",
                (event.ts, event.workflow_id, event.kind.value, event.step_id, json.dumps(event.payload)),
            ).fetchone()
        if row is None:
            raise RuntimeError("orchestration journal insert returned no seq")
        seq: int = row[0]
        return seq

    def events(self, workflow_id: str) -> list[HistoryEvent]:
        with psycopg.connect(self._conninfo, row_factory=dict_row) as conn:
            rows = conn.execute(
                f"SELECT seq, ts, workflow_id, kind, step_id, payload FROM {self._table} "
                "WHERE workflow_id = %s ORDER BY seq",
                (workflow_id,),
            ).fetchall()
        return [
            HistoryEvent(
                row["seq"], row["ts"], row["workflow_id"], EventKind(row["kind"]), row["step_id"], row["payload"]
            )
            for row in rows
        ]

    def workflow_ids(self) -> list[str]:
        with psycopg.connect(self._conninfo) as conn:
            rows = conn.execute(
                f"SELECT DISTINCT workflow_id FROM {self._table} ORDER BY workflow_id"
            ).fetchall()
        return [row[0] for row in rows]
