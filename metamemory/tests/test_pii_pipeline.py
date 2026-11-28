"""PII 落盘掩码验收（M2，v1.1 §4 动作链 + §5）：extract 派生条目脱敏，span 保位可锚定。

边界（定案）：仅掩 extract 路由的派生条目（object_value=派生断言面）；
verbatim 层（NLP 路径 S1）不掩码——条目=原文片段是 verbatim_only 契约本身；
episode 原文加密保管不变，授权读取走原文层（可读≠可出站语义不变）。
"""

import unittest

from common import IntegrationCase

from metamemory.config import MetaMemoryConfig
from metamemory.memory.ingest.organize import _to_entry

ROUTE_TEXT = "请联系 bob@example.com 获取资料"


def make_route(**overrides):
    return {
        "text": ROUTE_TEXT,
        "pii": True,
        "suspect": False,
        "confidence": 0.6,
        "subject": "alice",
        "predicate": "联系",
        "span": [8, 8 + len(ROUTE_TEXT)],
        "entry_type": "fact",
        "route": "extract",
        **overrides,
    }


def build_entry(case, route, mode=None):
    if mode is not None:
        case.context.config["memory"]["pii_mask_mode"] = mode
    input = {"episode_id": "ep_pii_1"}
    return _to_entry(case.store, route, input, case.tenant, "2026-11-28T00:00:00+00:00", mode or "redact")


class TestPiiEntryMasking(IntegrationCase):
    def test_redact_default_hides_email_and_preserves_span(self):
        entry = build_entry(self, make_route())
        self.assertNotIn("bob@example.com", entry.object_value)
        self.assertIn("█", entry.object_value)
        self.assertEqual(len(entry.object_value), len(ROUTE_TEXT))  # 等长：span 保位
        self.assertEqual(entry.anchor_span, (8, 8 + len(ROUTE_TEXT)))  # 锚定坐标不动
        self.assertEqual(entry.source_level, "S2")  # 非 suspect：置信/来源不变

    def test_hash_mode_stable_pseudonym(self):
        first = build_entry(self, make_route(), mode="hash")
        second = build_entry(self, make_route(), mode="hash")
        self.assertEqual(first.object_value, second.object_value)  # 同内容 → 同伪名（可关联不暴露）
        self.assertNotIn("bob@example.com", first.object_value)
        self.assertEqual(len(first.object_value), len(ROUTE_TEXT))

    def test_partial_mode_keeps_edges(self):
        entry = build_entry(self, make_route(), mode="partial")
        self.assertNotIn("bob@example.com", entry.object_value)
        email_start = ROUTE_TEXT.index("bob@example.com")
        email_len = len("bob@example.com")
        self.assertEqual(entry.object_value[email_start], "b")  # 首字符保留
        self.assertEqual(entry.object_value[email_start + email_len - 1], "m")  # 尾字符保留
        self.assertEqual(len(entry.object_value), len(ROUTE_TEXT))

    def test_non_pii_route_untouched(self):
        entry = build_entry(self, make_route(pii=False))
        self.assertEqual(entry.object_value, ROUTE_TEXT)  # 无 pii 旗标：不掩码

    def test_entry_id_stable_regardless_of_mode(self):
        redact_entry = build_entry(self, make_route(), mode="redact")
        hash_entry = build_entry(self, make_route(), mode="hash")
        self.assertEqual(redact_entry.entry_id, hash_entry.entry_id)  # 身份=episode+subject+predicate+span


class TestPiiMaskConfig(IntegrationCase):
    def test_invalid_mode_rejected_at_load(self):
        cfg = MetaMemoryConfig()
        cfg.memory.pii_mask_mode = "bogus"
        with self.assertRaises(ValueError):
            cfg.validate()

    def test_mode_sections_accepted(self):
        for mode in ("redact", "hash", "partial"):
            cfg = MetaMemoryConfig()
            cfg.memory.pii_mask_mode = mode
            cfg.validate()  # 不抛即合法


if __name__ == "__main__":
    unittest.main()
