"""提示词管理（M1 骨架）：版本化资产装载 + 渲染 + lineage 引用。

资产形态：`<root>/<task>/v<N>.md`，可选 frontmatter（`---` 行间的 `key: value`）；
变量占位 `{{var}}`。渲染返回 PromptRef（task/version/content_hash）供决策留痕
（v1.1 §4 差异①：哪条记忆出自哪个提示词版本，血缘可查）。
缺变量显式报错（P3：不静默缺省）。纯 stdlib，不引入 YAML 依赖。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path


class PromptError(Exception):
    """提示词资产/渲染错误：资产缺失、版本不存在、变量缺失。"""


_VAR = re.compile(r"\{\{(\w+)\}\}")


@dataclass(frozen=True)
class PromptRef:
    """渲染血缘引用：内容哈希随决策/条目留痕。"""

    task: str
    version: int
    content_hash: str


@dataclass(frozen=True)
class PromptTemplate:
    task: str
    version: int
    body: str
    meta: dict

    @property
    def variables(self) -> list[str]:
        return sorted(set(_VAR.findall(self.body)))

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.body.encode()).hexdigest()[:16]


def _parse_source(text: str) -> tuple[str, dict]:
    if not text.startswith("---"):
        return text, {}
    lines = text.splitlines()
    try:
        end = lines[1:].index("---") + 1
    except ValueError as exc:
        raise PromptError("unclosed frontmatter") from exc
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        key, _, value = line.partition(":")
        if key.strip():
            meta[key.strip()] = value.strip()
    return "\n".join(lines[end + 1 :]).lstrip("\n"), meta


class PromptRegistry:
    """提示词注册表：task → version → template；version=None 取最新。"""

    def __init__(self) -> None:
        self._tasks: dict[str, dict[int, PromptTemplate]] = {}

    @classmethod
    def load(cls, root: Path) -> PromptRegistry:
        registry = cls()
        if not root.is_dir():
            raise PromptError(f"prompt asset root not found: {root}")
        for task_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            for asset in sorted(task_dir.glob("v*.md")):
                try:
                    version = int(asset.stem[1:])
                except ValueError as exc:
                    raise PromptError(f"bad version name: {asset.name}") from exc
                body, meta = _parse_source(asset.read_text(encoding="utf-8"))
                registry.register(PromptTemplate(task_dir.name, version, body, meta))
        return registry

    def register(self, template: PromptTemplate) -> None:
        versions = self._tasks.setdefault(template.task, {})
        if template.version in versions:
            raise PromptError(f"duplicate prompt version: {template.task} v{template.version}")
        versions[template.version] = template

    def versions(self, task: str) -> list[int]:
        return sorted(self._tasks.get(task, {}))

    def get(self, task: str, version: int | None = None) -> PromptTemplate:
        versions = self._tasks.get(task)
        if not versions:
            raise PromptError(f"unknown prompt task: {task}")
        if version is None:
            version = max(versions)
        template = versions.get(version)
        if template is None:
            raise PromptError(f"unknown prompt version: {task} v{version}")
        return template

    def render(self, task: str, variables: dict, version: int | None = None) -> tuple[str, PromptRef]:
        """渲染并返回血缘引用；缺变量显式报错，不静默缺省。"""
        template = self.get(task, version)
        missing = [name for name in template.variables if name not in variables]
        if missing:
            raise PromptError(f"missing variables {missing} for {task} v{template.version}")
        text = _VAR.sub(lambda m: str(variables[m.group(1)]), template.body)
        return text, PromptRef(template.task, template.version, template.content_hash)
