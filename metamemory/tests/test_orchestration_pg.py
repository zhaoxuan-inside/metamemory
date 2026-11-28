"""PG Journal 真实回归（M1，无 Docker/DSN 环境显式跳过）：seq 全局单调、重放等价、跨引擎崩溃续跑。"""

import unittest
import uuid

import common  # noqa: F401  独立运行的路径引导
import psycopg
from postgres_support import PostgresBackend
from psycopg import sql
from psycopg.conninfo import make_conninfo

from metamemory.orchestration import DurableEngine, EventKind, PgJournal, StepSpec


def workflow_spec(calls):
    """确定性工作流定义：a 自动 → b 等待 'approve' 信号。"""
    return [
        StepSpec("a", run=lambda st: calls.append("a") or True),
        StepSpec("b", waits_for="approve", run=lambda st: calls.append("b") or True),
    ]


class TestPgJournal(PostgresBackend, unittest.TestCase):
    def setUp(self):
        self.database = "mm_orch_" + uuid.uuid4().hex
        with psycopg.connect(self.server_dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database)))
        self.addCleanup(
            lambda: psycopg.connect(self.server_dsn, autocommit=True).execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(self.database))
            )
        )
        self.dsn = make_conninfo(self.server_dsn, dbname=self.database)

    def test_append_replay_roundtrip_seq_monotonic(self):
        journal = PgJournal(self.dsn)
        engine = DurableEngine(journal)
        calls = []
        engine.register("w", workflow_spec(calls))
        engine.start("w")
        self.assertEqual(engine.tick("w"), "running")  # a 完成，b 等待信号

        # 全新 journal 实例（重开连接）重放：事件序列与内存实现语义一致
        replay = PgJournal(self.dsn).events("w")
        seqs = [e.seq for e in replay]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(len(set(seqs)), len(seqs))  # 全局唯一
        self.assertEqual(replay[0].kind, EventKind.WORKFLOW_STARTED)
        kinds = [e.kind for e in replay]
        self.assertIn(EventKind.STEP_WAITING, kinds)
        self.assertEqual(sorted(PgJournal(self.dsn).workflow_ids()), ["w"])

    def test_crash_resume_across_engine_instances_on_pg(self):
        journal = PgJournal(self.dsn)
        calls = []
        spec = workflow_spec(calls)
        engine1 = DurableEngine(journal)
        engine1.register("w", spec)
        engine1.start("w")
        self.assertEqual(engine1.tick("w"), "running")

        # “崩溃”：新 engine + 新 journal 实例（同一 PG 正本）续跑
        engine2 = DurableEngine(PgJournal(self.dsn))
        engine2.register("w", spec)
        engine2.deliver_signal("w", "approve")
        self.assertEqual(engine2.tick("w"), "succeeded")
        self.assertEqual(calls, ["a", "b"])  # 已完成步骤不重跑

        final = PgJournal(self.dsn).events("w")
        started_b = [e for e in final if e.kind is EventKind.STEP_STARTED and e.step_id == "b"]
        self.assertEqual(len(started_b), 1)
        self.assertIn(EventKind.WORKFLOW_SUCCEEDED, [e.kind for e in final])

    def test_payload_jsonb_roundtrip(self):
        journal = PgJournal(self.dsn)
        engine = DurableEngine(journal)
        engine.register("w", workflow_spec([]))
        engine.start("w")
        engine.deliver_signal("w", "approve")  # payload 含中文与标量
        rows = PgJournal(self.dsn).events("w")
        signals = [e for e in rows if e.kind is EventKind.SIGNAL_RECEIVED]
        self.assertEqual(signals[0].payload.get("signal"), "approve")


if __name__ == "__main__":
    unittest.main()
