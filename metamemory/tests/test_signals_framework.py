"""信号框架单测（M1）：采集（keyword/PII 模式）、加工（组合/优先级/fail-closed）、动作链（span 保位）。"""

import unittest

import common  # noqa: F401  独立运行的路径引导

from metamemory.signals import (
    DecisionRule,
    DecisionTable,
    KeywordSignal,
    KeywordSpec,
    SignalHit,
    find_pii_spans,
    mask_spans,
    tighten,
)


def signal(sid, hit=True, confidence=0.95, security=False):
    return SignalHit(sid, hit, confidence, security)


class TestKeywordSignal(unittest.TestCase):
    def test_hit_and_detail(self):
        sig = KeywordSignal(KeywordSpec("urgent", patterns=(r"\burgent\b",)))
        hit = sig.evaluate("this is URGENT business")
        self.assertTrue(hit.hit)
        self.assertFalse(hit.security)
        self.assertEqual(hit.detail["matches"], ["URGENT"])

    def test_no_hit_full_confidence(self):
        sig = KeywordSignal(KeywordSpec("calm", patterns=(r"\bcalm\b",)))
        self.assertFalse(sig.evaluate("nothing here").hit)
        self.assertEqual(sig.evaluate("nothing here").confidence, 1.0)


class TestDecisionTable(unittest.TestCase):
    def test_and_rule_requires_all(self):
        table = DecisionTable(
            [DecisionRule("combo", require_all=("a", "b"), actions=("route",))]
        )
        decision = table.resolve([signal("a"), signal("b")])
        self.assertEqual(decision.rule, "combo")
        self.assertEqual(decision.actions, ("route",))

    def test_or_rule_any_hit(self):
        table = DecisionTable([DecisionRule("either", require_any=("a", "b"))])
        self.assertEqual(table.resolve([signal("a")]).rule, "either")
        self.assertEqual(table.resolve([signal("b")]).rule, "either")
        self.assertNotEqual(table.resolve([signal("c")]).rule, "either")

    def test_priority_resolves_conflict(self):
        table = DecisionTable(
            [
                DecisionRule("low", require_any=("x",), priority=1),
                DecisionRule("high", require_any=("x",), priority=9),
            ]
        )
        self.assertEqual(table.resolve([signal("x")]).rule, "high")

    def test_default_fallback(self):
        table = DecisionTable([DecisionRule("fallback", is_default=True)])
        decision = table.resolve([signal("nope", hit=False)])
        self.assertEqual(decision.rule, "fallback")

    def test_security_hits_only_tighten_confidence(self):
        # P3：安全信号（0.2）压过规则基线 1.0 与普通信号 0.95
        table = DecisionTable([DecisionRule("r", require_any=("normal",))])
        decision = table.resolve(
            [signal("normal"), signal("injection", confidence=0.2, security=True)]
        )
        self.assertEqual(decision.confidence, 0.2)
        self.assertIn("injection", decision.hits)

    def test_at_most_one_default(self):
        with self.assertRaises(ValueError):
            DecisionTable(
                [DecisionRule("d1", is_default=True), DecisionRule("d2", is_default=True)]
            )

    def test_decision_hits_are_persistent_record(self):
        # 差异①：命中明细随决策返回，供 journal/审计留痕与评测回放
        table = DecisionTable([DecisionRule("r", require_any=("a",))])
        decision = table.resolve([signal("a"), signal("quiet", hit=False)])
        self.assertEqual(set(decision.hits), {"a"})


class TestFailClosed(unittest.TestCase):
    def test_tighten_can_only_lower(self):
        self.assertEqual(tighten(0.9, 0.3), 0.3)
        self.assertEqual(tighten(0.2, 0.9), 0.2)  # 放宽被拒绝

    def test_decision_tighten_monotonic(self):
        table = DecisionTable([DecisionRule("r", require_any=("a",))])
        decision = table.resolve([signal("a")])
        self.assertEqual(decision.tighten(0.1).confidence, 0.1)
        self.assertEqual(decision.tighten(1.0).confidence, decision.confidence)


class TestPiiSpans(unittest.TestCase):
    def test_email_phone_credential_bearer(self):
        text = "mail me at bob@example.com or 13912345678\napi_key = sk-abcdef123456\nBearer abcdef1234567890"
        kinds = {kind for _, _, kind in find_pii_spans(text)}
        self.assertEqual(kinds, {"email", "phone_cn", "credential", "bearer"})

    def test_no_overlap_priority(self):
        # 凭证赋值（group2=值）先扫先得，同区间的 email 被抑制（凭证 > email）
        text = "secret: bob@example.com"
        spans = find_pii_spans(text)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0][2], "credential")

    def test_bearer_kind(self):
        text = "header Bearer abcdef1234567890 tail"
        spans = find_pii_spans(text)
        self.assertEqual([k for _, _, k in spans], ["bearer"])


class TestMaskSpans(unittest.TestCase):
    def test_redact_preserves_length_and_offsets(self):
        text = "contact bob@example.com today"
        spans = find_pii_spans(text)
        masked = mask_spans(text, spans, "redact")
        self.assertEqual(len(masked), len(text))
        start, end, _ = spans[0]
        self.assertTrue(all(ch == "█" for ch in masked[start:end]))
        self.assertEqual(masked[:start], text[:start])  # 锚定 offset 恒成立

    def test_hash_mode_stable_pseudonymous(self):
        text = "mail bob@example.com"
        spans = find_pii_spans(text)
        first = mask_spans(text, spans, "hash")
        second = mask_spans(text, spans, "hash")
        self.assertEqual(first, second)
        self.assertEqual(len(first), len(text))
        self.assertNotIn("bob@example.com", first)

    def test_partial_keeps_edges(self):
        text = "call 13912345678 now"
        spans = find_pii_spans(text)
        masked = mask_spans(text, spans, "partial")
        start, end, _ = spans[0]
        self.assertEqual(masked[start], text[start])
        self.assertEqual(masked[end - 1], text[end - 1])
        self.assertEqual(len(masked), len(text))

    def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            mask_spans("abc", [(0, 3, "email")], "delete")


if __name__ == "__main__":
    unittest.main()
