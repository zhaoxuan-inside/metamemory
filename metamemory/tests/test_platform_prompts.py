"""提示词管理单测（M1）：资产装载、版本解析、渲染校验、lineage 引用。"""

import tempfile
import unittest
from pathlib import Path

import common  # noqa: F401  独立运行的路径引导

from metamemory.platform import PromptError, PromptRegistry, PromptTemplate


def write_asset(root: Path, task: str, name: str, text: str) -> None:
    task_dir = root / task
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / name).write_text(text, encoding="utf-8")


class TestLoadAndVersions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_versions_and_latest_default(self):
        write_asset(self.root, "extract", "v1.md", "one {{x}}")
        write_asset(self.root, "extract", "v2.md", "two {{x}}")
        registry = PromptRegistry.load(self.root)
        self.assertEqual(registry.versions("extract"), [1, 2])
        self.assertEqual(registry.get("extract").version, 2)
        self.assertEqual(registry.get("extract", 1).version, 1)

    def test_unknown_task_or_version_explicit(self):
        registry = PromptRegistry()
        with self.assertRaises(PromptError):
            registry.get("nope")
        write_asset(self.root, "t", "v1.md", "x")
        registry = PromptRegistry.load(self.root)
        with self.assertRaises(PromptError):
            registry.get("t", 9)

    def test_duplicate_version_rejected(self):
        registry = PromptRegistry()
        registry.register(PromptTemplate("t", 1, "a", {}))
        with self.assertRaises(PromptError):
            registry.register(PromptTemplate("t", 1, "b", {}))

    def test_frontmatter_parsed(self):
        write_asset(self.root, "extract", "v1.md", "---\nmodel: m1\n---\nbody {{x}}")
        template = PromptRegistry.load(self.root).get("extract")
        self.assertEqual(template.meta, {"model": "m1"})
        self.assertEqual(template.body, "body {{x}}")

    def test_missing_root_explicit(self):
        with self.assertRaises(PromptError):
            PromptRegistry.load(self.root / "absent")


class TestRender(unittest.TestCase):
    def test_render_substitutes_and_returns_lineage_ref(self):
        registry = PromptRegistry()
        registry.register(PromptTemplate("nli", 1, "claim {{claim}} vs span {{span}}", {}))
        text, ref = registry.render("nli", {"claim": "A", "span": "B"})
        self.assertEqual(text, "claim A vs span B")
        self.assertEqual(ref.task, "nli")
        self.assertEqual(ref.version, 1)
        self.assertEqual(len(ref.content_hash), 16)
        # 血缘稳定：同版本同内容 → 同 hash（决策留痕可对账）
        _, ref2 = registry.render("nli", {"claim": "X", "span": "Y"})
        self.assertEqual(ref.content_hash, ref2.content_hash)

    def test_missing_variable_explicit_error(self):
        registry = PromptRegistry()
        registry.register(PromptTemplate("t", 1, "need {{a}} and {{b}}", {}))
        with self.assertRaises(PromptError) as ctx:
            registry.render("t", {"a": 1})
        self.assertIn("b", str(ctx.exception))

    def test_variables_extracted(self):
        template = PromptTemplate("t", 1, "{{a}} {{b}} {{a}}", {})
        self.assertEqual(template.variables, ["a", "b"])


if __name__ == "__main__":
    unittest.main()
