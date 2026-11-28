"""仓库边界检查：语法、空实现、替身、运行数据、声明式流程引用和 import 分层方向。"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PYTHON_ROOTS = (REPO / "metamemory", REPO / "metamemory_console", REPO / "metamemory-eval")
DOUBLE_NAME = re.compile(r"(^|_)(fake|mock|stub|dummy)(_|$)|^(Fake|Mock|Stub|Dummy)|^_(Fake|Mock|Stub|Dummy)")


# import 分层方向规则（ADR-007/008）。每条：(适用区域, 禁止导入的模块前缀, 说明)。
# R3 激活：domain/ingest/query 读路径谓词已 SPI 化（domain/policies.py），倒置消解，规则生效。
IMPORT_RULES: list[tuple[str, str, str]] = [
    ("framework", "metamemory.", "框架内核禁止 import 记忆基底/能力包（单向依赖）"),
    ("shell-api", "metamemory.capabilities", "应用壳禁止 import 能力包内部（只经 ActionTable 分派）"),
    ("shell-client", "metamemory.capabilities", "客户端禁止 import 能力包内部"),
    ("substrate-core:domain", "metamemory.memory.protocol", "domain 禁止 import protocol（读策略 SPI，ADR-008）"),
    ("substrate-core:ingest", "metamemory.memory.protocol", "ingest 禁止 import protocol（单向依赖）"),
    ("substrate-core:query", "metamemory.memory.protocol", "query 禁止 import protocol（单向依赖）"),
]


def _zone(path: Path) -> str:
    """把仓库内文件路径归入 ADR-007 分层区域。"""
    rel = path.relative_to(REPO).as_posix()
    if rel.startswith("metamemory/src/metamemory_framework/"):
        return "framework"
    if rel.startswith("metamemory/src/metamemory/"):
        sub = rel[len("metamemory/src/metamemory/"):]
        if sub.startswith("capabilities/"):
            parts = sub.split("/")
            return f"pack:{parts[1]}" if len(parts) > 2 else "capabilities-root"
        if sub.startswith(("memory/domain/", "memory/ingest/", "memory/query/")):
            return f"substrate-core:{sub.split('/')[1]}"
        if sub.startswith("memory/protocol/"):
            return "substrate-protocol"
        return "substrate-root"
    if rel.startswith("metamemory/api/"):
        return "shell-api"
    if rel.startswith("metamemory/src/metamemory_client/"):
        return "shell-client"
    return "other"


def _imported_modules(node: ast.AST) -> list[str]:
    if isinstance(node, ast.ImportFrom):
        return [node.module or ""] if node.level == 0 else []
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    return []


def _body(node):
    statements = list(node.body)
    if (
        statements
        and isinstance(statements[0], ast.Expr)
        and isinstance(statements[0].value, ast.Constant)
        and isinstance(statements[0].value.value, str)
    ):
        statements.pop(0)
    return statements


def scan() -> dict:
    findings = []
    files = []
    for root in PYTHON_ROOTS:
        for path in root.rglob("*.py"):
            if any(part in ("__pycache__", "var", ".venv") for part in path.relative_to(root).parts):
                continue
            files.append(path)
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            runtime = "tests" not in path.parts and "tools" not in path.parts
            for node in ast.walk(tree):
                label = f"{path.relative_to(REPO)}:{getattr(node, 'lineno', 1)}"
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and DOUBLE_NAME.search(
                    node.name
                ):
                    findings.append(f"{label}: 测试替身命名 {node.name}")
                if isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if module == "unittest.mock" or module.startswith("unittest.mock.") or module == "mock":
                        findings.append(f"{label}: 禁止导入替身库")
                    if runtime and (module == "common" or module.startswith("tests.")):
                        findings.append(f"{label}: 运行代码依赖测试代码")
                if isinstance(node, ast.Import) and any(a.name in ("mock", "unittest.mock") for a in node.names):
                    findings.append(f"{label}: 禁止导入替身库")
                for module in _imported_modules(node):
                    zone = _zone(path)
                    for rule_zone, banned, why in IMPORT_RULES:
                        if zone == rule_zone and module.startswith(banned):
                            findings.append(f"{label}: {why}（import {module}）")
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    parent = parents.get(node)
                    protocol = isinstance(parent, ast.ClassDef) and any(
                        isinstance(b, ast.Name) and b.id == "Protocol" for b in parent.bases
                    )
                    body = _body(node)
                    empty = not body or all(
                        isinstance(stmt, ast.Pass)
                        or isinstance(stmt, ast.Expr)
                        and isinstance(stmt.value, ast.Constant)
                        and stmt.value.value is Ellipsis
                        for stmt in body
                    )
                    if empty and not protocol:
                        findings.append(f"{label}: 空函数实现 {node.name}")
                if (
                    isinstance(node, ast.Raise)
                    and isinstance(node.exc, ast.Call)
                    and isinstance(node.exc.func, ast.Name)
                    and node.exc.func.id == "NotImplementedError"
                ):
                    findings.append(f"{label}: 未实现路径")
    for source in (REPO / "metamemory" / "src", REPO / "metamemory" / "api", REPO / "metamemory_console"):
        for path in source.rglob("*"):
            if path.is_file() and (
                path.suffix in (".db", ".sqlite", ".sqlite3", ".jsonl") or path.name.endswith((".db-wal", ".db-shm"))
            ):
                findings.append(f"{path.relative_to(REPO)}: 运行数据混入源码目录")
    # Registered migration assets must be DDL; data seeds are not source assets.
    for path in (REPO / "metamemory" / "schemas").glob("*.sql"):
        if re.search(r"(?im)^\s*INSERT\s+INTO", path.read_text()):
            findings.append(f"{path.relative_to(REPO)}: schema 内含预置业务数据")
    return {"python_files": len(files), "findings": findings, "ok": not findings}


def main() -> int:
    result = scan()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
