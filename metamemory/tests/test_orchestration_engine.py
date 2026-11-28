"""Durable Engine 单测（M1）：拓扑调度、崩溃恢复（重放续跑）、signal 唤醒、timer 到期、saga 补偿。"""

import unittest

import common  # noqa: F401  独立运行的路径引导

from metamemory.orchestration import (
    DurableEngine,
    EventKind,
    InMemoryJournal,
    StepSpec,
    WorkflowError,
)


def make_engine(clock=None):
    journal = InMemoryJournal()
    return DurableEngine(journal, clock=clock or (lambda: 100.0)), journal


class TestTopology(unittest.TestCase):
    def test_requires_gate_and_completion(self):
        engine, journal = make_engine()
        calls = []
        steps = [
            StepSpec("a", run=lambda st: calls.append("a") or True),
            StepSpec("b", requires=("a",), run=lambda st: calls.append("b") or True),
        ]
        engine.register("w", steps)
        engine.start("w")
        self.assertEqual(engine.tick("w"), "succeeded")
        self.assertEqual(calls, ["a", "b"])
        kinds = [e.kind for e in journal.events("w")]
        self.assertIn(EventKind.WORKFLOW_SUCCEEDED, kinds)
        # 每步先 STARTED 后 SUCCEEDED
        self.assertLess(kinds.index(EventKind.STEP_STARTED), kinds.index(EventKind.STEP_SUCCEEDED))

    def test_unknown_requires_rejected_at_register(self):
        engine, _ = make_engine()
        with self.assertRaises(WorkflowError):
            engine.register("w", [StepSpec("b", requires=("ghost",))])

    def test_start_is_idempotent_guarded(self):
        engine, _ = make_engine()
        engine.register("w", [StepSpec("a")])
        engine.start("w")
        with self.assertRaises(WorkflowError):
            engine.start("w")


class TestCrashResume(unittest.TestCase):
    def test_replay_resume_without_rerunning_completed_steps(self):
        journal = InMemoryJournal()
        calls = []
        spec = [
            StepSpec("a", run=lambda st: calls.append("a") or True),
            StepSpec("b", waits_for="approve", run=lambda st: calls.append("b") or True),
        ]
        engine1 = DurableEngine(journal)
        engine1.register("w", spec)
        engine1.start("w")
        self.assertEqual(engine1.tick("w"), "running")  # a 完成，b 等待信号
        self.assertEqual(calls, ["a"])

        # “崩溃”：换新 engine 实例挂同一 journal（工作流定义=代码，状态=正本）
        engine2 = DurableEngine(journal)
        engine2.register("w", spec)
        engine2.deliver_signal("w", "approve")
        self.assertEqual(engine2.tick("w"), "succeeded")
        self.assertEqual(calls, ["a", "b"])  # 已完成步骤不重跑
        started_b = [
            e for e in journal.events("w")
            if e.kind is EventKind.STEP_STARTED and e.step_id == "b"
        ]
        self.assertEqual(len(started_b), 1)  # 恰好执行一次


class TestTimer(unittest.TestCase):
    def test_wait_timeout_fails_workflow_by_default_policy(self):
        now = [100.0]
        journal = InMemoryJournal()
        engine = DurableEngine(journal, clock=lambda: now[0])
        fired = []
        steps = [
            StepSpec(
                "gate",
                waits_for="external",
                timeout_seconds=5.0,
                run=lambda st: fired.append("gate") or True,
            )
        ]
        engine.register("w", steps)
        engine.start("w")
        self.assertEqual(engine.tick("w"), "running")  # 等待中，timer 设定
        now[0] = 106.0  # 越过到期
        self.assertEqual(engine.tick("w"), "failed")  # 默认策略：到期 fail
        self.assertEqual(fired, [])  # 步骤未执行
        kinds = [e.kind for e in journal.events("w")]
        self.assertIn(EventKind.TIMER_FIRED, kinds)
        self.assertIn(EventKind.WORKFLOW_FAILED, kinds)


class TestSaga(unittest.TestCase):
    def test_failure_triggers_compensation_then_workflow_failed(self):
        engine, journal = make_engine()
        compensated = []

        def boom(state):
            raise ValueError("downstream exploded")

        steps = [StepSpec("risky", run=boom, compensation=lambda st: compensated.append(True))]
        engine.register("w", steps)
        engine.start("w")
        self.assertEqual(engine.tick("w"), "failed")
        self.assertEqual(compensated, [True])
        kinds = [e.kind for e in journal.events("w")]
        self.assertIn(EventKind.SAGA_COMPENSATED, kinds)
        self.assertIn(EventKind.WORKFLOW_FAILED, kinds)


class TestUnregistered(unittest.TestCase):
    def test_tick_unregistered_rejected(self):
        engine, _ = make_engine()
        with self.assertRaises(WorkflowError):
            engine.tick("ghost")


if __name__ == "__main__":
    unittest.main()
