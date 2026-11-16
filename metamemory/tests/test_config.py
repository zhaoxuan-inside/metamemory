"""配置面测试：默认值、JSON 装载、环境变量覆盖、档位校验（问题 2/3 的载体）。"""

import json
import os
import tempfile
import unittest

import common  # noqa: F401  独立运行的路径引导

from metamemory.config import MetaMemoryConfig, load_config


class TestDefaults(unittest.TestCase):
    def test_documented_defaults(self):
        cfg = MetaMemoryConfig()
        self.assertEqual(cfg.profile, "lite")  # 推荐默认：本地全闭环
        self.assertEqual(cfg.memory.reconsolidation_window_hours, 72)  # 约束 11
        self.assertEqual(cfg.recall.rrf_k, 60)  # 技术词典
        self.assertEqual(cfg.recall.top_k, 10)
        self.assertEqual(cfg.recall.token_budget, 2048)
        self.assertEqual(cfg.inference.prompt_version, "v1")  # 网关幂等键组成（ADR-006 唯一路径）
        self.assertEqual(cfg.quota.discovery_slots_free, 3)  # G3 口径
        self.assertTrue(cfg.governance.purpose_gate_enforced)  # 约束 16 本期必做

    def test_to_dict_roundtrip(self):
        cfg = MetaMemoryConfig.from_dict(MetaMemoryConfig().to_dict())
        self.assertEqual(cfg.memory.reconsolidation_window_hours, 72)

    def test_invalid_profile_rejected(self):
        with self.assertRaises(ValueError):
            MetaMemoryConfig(profile="full")


class TestLoadConfig(unittest.TestCase):
    def test_json_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"profile": "lite", "recall": {"top_k": 25}}, fh)
            path = fh.name
        try:
            cfg = load_config(path)
            self.assertEqual(cfg.profile, "lite")
            self.assertEqual(cfg.recall.top_k, 25)
            self.assertEqual(cfg.recall.rrf_k, 60)  # 未覆盖项保持默认
        finally:
            os.unlink(path)

    def test_env_override(self):
        env = {
            "METAMEMORY_PROFILE": "lite",
            "METAMEMORY_RECALL_TOP_K": "30",
            "METAMEMORY_MEMORY_RECONSOLIDATION_WINDOW_HOURS": "48",
        }
        saved = {k: os.environ.pop(k, None) for k in env}
        os.environ.update(env)
        try:
            cfg = load_config()
            self.assertEqual(cfg.profile, "lite")
            self.assertEqual(cfg.recall.top_k, 30)
            self.assertEqual(cfg.memory.reconsolidation_window_hours, 48)
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v


class TestConfigurationBoundaries(unittest.TestCase):
    def test_source_and_configuration_cannot_be_data_directories(self):
        from metamemory.config import CODE_ROOT

        for name in ("src", "config", "schemas", "tests"):
            values = MetaMemoryConfig().to_dict()
            values["storage"]["data_dir"] = str(CODE_ROOT / name / "runtime")
            with self.subTest(name=name), self.assertRaises(ValueError):
                MetaMemoryConfig.from_dict(values)

    def test_numeric_credential_remains_a_string(self):
        name = "METAMEMORY_INFERENCE_API_KEY"
        saved = os.environ.get(name)
        os.environ[name] = "123456789"
        try:
            self.assertIsInstance(load_config().inference.api_key, str)
        finally:
            if saved is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = saved

    def test_unknown_configuration_does_not_silently_disappear(self):
        with self.assertRaises(ValueError):
            MetaMemoryConfig.from_dict({"recall_typo": {"top_k": 2}})
        with self.assertRaises(TypeError):
            MetaMemoryConfig.from_dict({"recall": {"top_kk": 2}})

    def test_explicit_missing_file_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                load_config(directory + "/missing.json")

    def test_mandatory_governance_cannot_be_disabled(self):
        for field in ("purpose_gate_enforced", "review_queue_enabled"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                MetaMemoryConfig.from_dict({"governance": {field: False}})


if __name__ == "__main__":
    unittest.main()
