"""输入规则用真实原文，模型输出解析使用独立解析器验证。"""

from common import IntegrationCase

from metamemory.memory.ingest.extract import _parse_verdict, anchor_span
from metamemory.memory.ingest.fastpath import fastpath_store
from metamemory.memory.ingest.steps import normalize_event, pre_gate, segment_units, select_worthiness


class TestIngest(IntegrationCase):
    def test_whitespace_and_offsets_remain_original(self):
        event = self.document_event()
        event["content"] = "  " + event["content"] + "  "
        _, fp = self.call(fastpath_store, {"event": event})
        _, norm = self.call(normalize_event, {"event": event})
        self.assertEqual(norm["normalized"]["content"], event["content"])
        _, segmented = self.call(segment_units, {**norm, "episode_id": fp["episode_id"]})
        for item in segmented["segments"]:
            start, end = item["span"]
            self.assertEqual(event["content"][start:end], item["text"])

    def test_real_config_changes_segmentation_version(self):
        self.context.config["memory"]["segment_param_version"] = "audit-v1"
        _, fp = self.call(fastpath_store, {"event": self.document_event()})
        _, norm = self.call(normalize_event, {"event": self.document_event()})
        self.call(segment_units, {**norm, "episode_id": fp["episode_id"]})
        self.assertTrue(all(s.param_version == "audit-v1" for s in self.store.segments.values()))

    def test_config_controls_worthiness_and_injection_detection(self):
        text = self.document_event()["content"]
        self.context.config["memory"]["injection_patterns"] = ["MetaMemory"]
        _, gate = self.call(pre_gate, {"segments": [{"text": text}]})
        self.assertTrue(gate["gated"][0]["suspect"])
        self.context.config["memory"]["worthiness_high"] = 0
        self.context.config["memory"]["worthiness_mid"] = 0
        self.context.config["memory"]["negative_words"] = []
        _, selected = self.call(select_worthiness, gate)
        self.assertEqual(selected["worthiness"], "high")

    def test_quote_must_match_completely(self):
        text = self.document_event()["content"]
        quote = text[:20] + "不存在的引文结尾"
        _, result = self.call(anchor_span, {"quote": quote, "episode_content": text})
        self.assertFalse(result["anchored"])

    def test_nli_parser_rejects_unknown_confidence(self):
        self.assertIsNone(_parse_verdict('{"verdict":"entail"}'))
        self.assertIsNone(_parse_verdict('{"verdict":"entail","confidence":true}'))
        self.assertIsNone(_parse_verdict('{"verdict":"entail","confidence":1.5}'))
        self.assertIsNone(_parse_verdict("not json"))
