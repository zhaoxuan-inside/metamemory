"""真实模型集成验证；显式运行 MM_RUN_GATEWAY_TESTS=1，绝不提供替代响应。"""

import os
import unittest

from common import REPO_ROOT, IntegrationCase

from metamemory.config import load_config
from metamemory.memory.ingest.extract import extract_deep, verify_entailment
from metamemory_framework.adapters.inference import load_provider


@unittest.skipUnless(
    os.environ.get("MM_RUN_GATEWAY_TESTS") == "1", "真实模型测试未执行：设置 MM_RUN_GATEWAY_TESTS=1 并配置可用网关"
)
class TestRealGateway(IntegrationCase):
    def setUp(self):
        super().setUp()
        self.cfg = load_config()
        if not self.cfg.inference.base_url or not self.cfg.inference.model:
            self.fail("真实模型测试缺推理网关配置")
        self.provider = load_provider(self.cfg.to_dict()["inference"])
        self.composition["inference"] = self.provider
        self.context.deps["inference"] = self.provider
        self.context.config["inference"] = self.cfg.to_dict()["inference"]

    def test_gateway_extracts_anchored_document_and_uses_cache(self):
        text = (REPO_ROOT / "_01_business" / "01_requirements.md").read_text(encoding="utf-8").split("## 2.")[0]
        payload = {"selected": [{"text": text, "worthiness": "high"}], "normalized": {"content": text}}
        ok, out = self.call(extract_deep, payload)
        self.assertTrue(ok)
        self.assertTrue(out["candidates"])
        self.assertTrue(all(c["anchored"] for c in out["candidates"]))
        before = self.composition["call_cache"].hits
        ok, replay = self.call(extract_deep, payload)
        self.assertTrue(ok)
        self.assertEqual(out, replay)
        self.assertGreater(self.composition["call_cache"].hits, before)

    def test_nli_on_actual_project_statement(self):
        text = "核心层只做两件事：接收信息与查询信息"
        ok, out = self.call(
            verify_entailment,
            {"atom_text": text, "span_text": (REPO_ROOT / "business" / "01_设计原理.md").read_text()[:3000]},
        )
        self.assertTrue(ok)
        self.assertEqual(out["verdict"], "entail")

    def test_actual_embeddings_when_configured(self):
        if not self.cfg.inference.embedding_model:
            self.skipTest("真实 embedding_model 未配置")
        vectors = self.provider.embed(["MetaMemory"])
        self.assertEqual(len(vectors), 1)
        self.assertTrue(vectors[0])
        self.assertTrue(all(isinstance(x, (int, float)) for x in vectors[0]))
