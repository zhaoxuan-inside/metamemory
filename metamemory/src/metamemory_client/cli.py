"""可安装的记忆客户端，stdout 为结构化结果；凭证不出现在命令行参数中。"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from importlib.resources import files
from pathlib import Path

from .capture import capture, file_event, hook
from .config import load_client_config
from .http import ClientError, MemoryClient
from .outbox import CaptureOutbox


def main():
    parser = argparse.ArgumentParser(description="MetaMemory HTTP/MCP 客户端")
    parser.add_argument("--config", help="独立客户端配置 JSON 路径")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor")
    recall = commands.add_parser("recall")
    recall.add_argument("query")
    recall.add_argument("--token-budget", type=int, default=2048)
    add = commands.add_parser("capture-file")
    add.add_argument("path")
    flush = commands.add_parser("flush")
    flush.add_argument("--wait", action="store_true")
    status = commands.add_parser("status")
    status.add_argument("task_id")
    status.add_argument("--wait", action="store_true")
    commands.add_parser("hook")
    install = commands.add_parser("install-skill")
    install.add_argument("--target-dir", required=True)
    export = commands.add_parser("export-config")
    export.add_argument("--tool", choices=("codex", "claude-code", "cursor"), required=True)
    export.add_argument("--client-config", required=True)
    export.add_argument("--hooks", action="store_true", help="额外生成 Claude Code 的正式生命周期钩子配置")
    args = parser.parse_args()
    try:
        if args.command == "install-skill":
            source = Path(str(files("metamemory_client").joinpath("skill")))
            target = Path(args.target_dir).expanduser().resolve() / "metamemory"
            if target.exists():
                raise ValueError("目标 Skill 已存在，拒绝覆盖用户修改")
            shutil.copytree(source, target)
            out = {"installed": str(target)}
        elif args.command == "export-config":
            out = export_config(args.tool, args.client_config, args.hooks)
        else:
            client = MemoryClient(load_client_config(args.config))
            if args.command == "doctor":
                out = {"identity": client.identity(), "health": client.request("GET", "/health/ready")}
            elif args.command == "recall":
                out = client.request("POST", "/v1/context", {"query": args.query, "token_budget": args.token_budget})
            elif args.command == "capture-file":
                out = capture(client, file_event(args.path))
            elif args.command == "flush":
                out = {"deliveries": CaptureOutbox(client.config).flush(client)}
                if args.wait:
                    out["tasks"] = [
                        {"task_id": r["task_id"], "status": client.wait(r["task_id"])["status"]}
                        for r in out["deliveries"]
                        if r["task_id"]
                    ]
            elif args.command == "status":
                out = client.wait(args.task_id) if args.wait else client.status(args.task_id)
            else:
                try:
                    event = json.load(sys.stdin)
                    out = hook(client, event)
                except (OSError, ClientError, ValueError) as exc:
                    print(json.dumps({"memory_hook_error": str(exc)}), file=sys.stderr)
                    out = {}
                if "capture" in out:
                    print(json.dumps(out), file=sys.stderr)
                    out = {}
        print(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))
    except (OSError, ClientError, ValueError, TimeoutError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        if args.command == "hook":
            print("{}")
            return
        raise SystemExit(2) from None


def export_config(tool, client_config, hooks=False):
    config_path = str(Path(client_config).expanduser().resolve(strict=True))
    command = str(Path(sys.executable).absolute())
    if tool == "codex":
        return (
            "[mcp_servers.metamemory]\ncommand = "
            + json.dumps(command)
            + '\nargs = ["-m", "metamemory_client.bridge"]\n'
            "[mcp_servers.metamemory.env]\nMM_CLIENT_CONFIG = " + json.dumps(config_path) + "\n"
        )
    result = {
        "mcpServers": {
            "metamemory": {
                "command": command,
                "args": ["-m", "metamemory_client.bridge"],
                "env": {"MM_CLIENT_CONFIG": config_path},
            }
        }
    }
    if hooks:
        if tool != "claude-code":
            raise ValueError("当前生命周期钩子适配器为 Claude Code；其他工具使用 MCP + Skill")
        import shlex

        hook_command = shlex.join([command, "-m", "metamemory_client", "--config", config_path, "hook"])
        result = {
            "mcp": result,
            "settings": {
                "hooks": {
                    event: [{"hooks": [{"type": "command", "command": hook_command, "timeout": 15}]}]
                    for event in ("UserPromptSubmit", "Stop")
                }
            },
        }
    return result
