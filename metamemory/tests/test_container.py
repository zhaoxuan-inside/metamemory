"""容器直接执行正式步骤，异常来自真实依赖/契约错误。"""

from common import IntegrationCase

from metamemory_framework.container.policy import resolve_policy
from metamemory_framework.container.runner import run_step


class TestContainer(IntegrationCase):
    def test_real_normalization_step(self):
        ok, out = self.call(
            run_step, {"step_name": "ingest.normalize_event", "input_map": {"event": self.document_event()}}
        )
        self.assertTrue(ok)
        self.assertEqual(out["normalized"]["content"], self.document_event()["content"])
        self.assertIn("ingest.normalize_event", self.metrics.durations)

    def test_missing_step_fails(self):
        ok, _ = self.call(run_step, {"step_name": "absent.step"})
        self.assertFalse(ok)
        self.assertEqual(self.evolution.reason_code, "STEP_NOT_REGISTERED")

    def test_real_dependency_failure_has_no_fabricated_result(self):
        ok, out = self.call(
            run_step,
            {
                "step_name": "ingest.extract_deep",
                "input_map": {"selected": []},
                "policy_config": {"DependencyError": {"action": "retry", "max": 0}},
            },
        )
        self.assertFalse(ok)
        self.assertNotIn("candidates", out)
        self.assertEqual(self.evolution.reason_code, "DEPENDENCYERROR")

    def test_contract_failure_goes_to_review(self):
        ok, out = self.call(
            run_step,
            {
                "step_name": "ingest.normalize_event",
                "input_map": {},
                "contract": {"input": {"event": {"path": "$.absent", "required": True}}},
            },
        )
        self.assertTrue(ok)
        self.assertEqual(out["status"], "review")
        self.assertTrue(out["review_refs"])

    def test_abstain_cannot_be_retried(self):
        with self.assertRaises(ValueError):
            self.call(
                resolve_policy, {"error_type": "Undecidable", "policy_config": {"Undecidable": {"action": "retry"}}}
            )
