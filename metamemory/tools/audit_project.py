"""仓库边界检查：语法、空实现、替身、运行数据和声明式流程引用。"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PYTHON_ROOTS = (REPO / "metamemory", REPO / "metamemory_console", REPO / "metamemory-eval")
DOUBLE_NAME = re.compile(r"(^|_)(fake|mock|stub|dummy)(_|$)|^(Fake|Mock|Stub|Dummy)|^_(Fake|Mock|Stub|Dummy)")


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
