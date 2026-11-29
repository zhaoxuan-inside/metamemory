"""在隔离 Compose 项目验收真实生产镜像，结束清理本次创建的服务/卷。"""

import argparse
import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from metamemory_client.capture import file_event  # noqa: E402
from metamemory_client.config import ClientConfig  # noqa: E402
from metamemory_client.http import MemoryClient  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="metamemory:verify", help="预先构建的当前源码镜像")
    parser.add_argument("--client-python", help="已安装发行 wheel 的 Python 解释器")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("METAMEMORY_", "MM_"))}
    report = {"checks": []}
    with tempfile.TemporaryDirectory(prefix="metamemory-release-") as directory:
        local = Path(directory)
        config = local / "server.json"
        config.write_text(json.dumps({"processing": {"mode": "nlp"}}))
        password = secrets.token_hex(24)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        env.update(
            METAMEMORY_CONFIG_FILE=str(config),
            POSTGRES_PASSWORD=password,
            METAMEMORY_STORAGE_POSTGRES_DSN=f"postgresql://metamemory:{password}@postgres/metamemory",
            METAMEMORY_KEK=secrets.token_hex(32),
            METAMEMORY_PORT=str(port),
        )
        override = local / "override.yaml"
        override.write_text(
            "services:\n  api:\n    image: " + args.image + "\n  worker:\n    image: " + args.image + "\n"
        )
        project = "mm-verify-" + secrets.token_hex(5)
        command = ["docker", "compose", "-p", project, "-f", str(ROOT / "deploy/compose.yaml"), "-f", str(override)]

        def compose(*parts):
            result = subprocess.run(command + list(parts), env=env, text=True, capture_output=True)
            if result.returncode:
                raise RuntimeError(result.stderr.replace(password, "[redacted]"))
            return result.stdout

        def until(operation, predicate, timeout=240):
            deadline, last = time.monotonic() + timeout, None
            while time.monotonic() < deadline:
                try:
                    last = operation()
                    if predicate(last):
                        return last
                except (OSError, RuntimeError):
                    last = None
                time.sleep(0.2)
            raise TimeoutError("真实部署未达到预期状态: " + str(last))

        current_check = "compose-up"
        try:
            compose("up", "-d", "--no-build")
            current_check = "bootstrap-create-key"
            key = compose(
                "exec",
                "-T",
                "api",
                "python",
                "bootstrap.py",
                "--create-key",
                "--tenant",
                "release",
                "--domain",
                "release",
                "--actor",
                "release",
            ).strip()
            key_file = local / "key"
            key_file.write_text(key)
            key_file.chmod(0o600)
            client_cfg = ClientConfig(
                url=f"http://127.0.0.1:{port}", api_key_file=str(key_file), data_dir=str(local / "capture")
            )
            client = MemoryClient(client_cfg)
            until(lambda: client.request("GET", "/health/ready"), lambda result: result["status"] == "ready")
            report["checks"].append("production-postgres-api-worker-ready-without-model")
            current_check = "actual-document-nlp-anchor-retrieval-idempotency"
            source = ROOT.parent / "README.md"
            event = file_event(source)
            accepted = client.add(event)
            task = client.wait(accepted["task_id"], timeout=300)
            assert task["status"] == "succeeded", task["status"]
            results = client.request("POST", "/v1/search", {"query": "MetaMemory"})
            assert results["items"]
            for item in results["items"]:
                assert item["processing"]["verification"] == "verbatim_only"
                span = item["span"]
                assert event["content"][span["start"] : span["end"]] == item["content"]
            assert client.add(event)["task_id"] == accepted["task_id"]
            report["checks"].append("actual-document-nlp-anchor-retrieval-idempotency")
            # Stop the real Worker, accept another real source, and verify it completes after restart.
            current_check = "worker-stop-durable-acceptance-restart-api-retrieval"
            compose("stop", "worker")
            queued = client.add(file_event(ROOT.parent / "_01_business/01_requirements.md"))
            assert client.status(queued["task_id"])["status"] == "pending"
            compose("up", "-d", "--no-build", "worker")
            assert client.wait(queued["task_id"], timeout=300)["status"] == "succeeded"
            compose("restart", "api")
            until(lambda: client.request("GET", "/health/ready"), lambda result: result["status"] == "ready")
            assert client.request("POST", "/v1/context", {"query": "MetaMemory"})["context"]
            report["checks"].append("worker-stop-durable-acceptance-restart-api-retrieval")
            # Official SDK over an independent stdio process, optionally using the installed wheel.
            current_check = "installed-wheel-skill-resource-installation"
            client_config = local / "client.json"
            client_config.write_text(json.dumps(client_cfg.__dict__))
            bridge_env = {**env, "MM_CLIENT_CONFIG": str(client_config)}
            if args.client_python:
                bridge_env.pop("PYTHONPATH", None)
                python = args.client_python
                subprocess.run(
                    [python, "-m", "metamemory_client", "install-skill", "--target-dir", str(local / "skills")],
                    env=bridge_env,
                    capture_output=True,
                    check=True,
                )
                assert (local / "skills/metamemory/SKILL.md").is_file()
                report["checks"].append("installed-wheel-skill-resource-installation")
            else:
                python = sys.executable
                bridge_env["PYTHONPATH"] = str(ROOT / "src")
            current_check = "official-mcp-client-independent-stdio-bridge"

            async def mcp():
                async with stdio_client(
                    StdioServerParameters(command=python, args=["-m", "metamemory_client.bridge"], env=bridge_env)
                ) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool("memory.search", {"query": "MetaMemory"})
                        assert not result.isError and result.structuredContent["items"]

            asyncio.run(mcp())
            report["checks"].append("official-mcp-client-independent-stdio-bridge")
            backup = compose("exec", "-T", "api", "python", "bootstrap.py", "--backup").strip()
            # pg_dump custom archive is read by a real pg_restore into a separate empty database.
            restore = (
                """import os, subprocess, bootstrap
from psycopg.conninfo import make_conninfo, conninfo_to_dict
import psycopg
cfg=bootstrap.load_config()
with psycopg.connect(cfg.storage.postgres_dsn, autocommit=True) as db:
    db.execute('CREATE DATABASE restored')
dsn=make_conninfo(cfg.storage.postgres_dsn,dbname='restored')
connection=conninfo_to_dict(dsn)
environment={**os.environ,**{env:connection[key] for key,env in
    [('host','PGHOST'),('user','PGUSER'),('password','PGPASSWORD')]}}
subprocess.run(['pg_restore','--exit-on-error','--dbname=restored',BACKUP_PATH],env=environment,check=True)
cfg.storage.postgres_dsn=dsn
c=bootstrap.build_composition(config=cfg)
try:
    assert len(c['store'].episodes)==2
    assert len(c['store'].entries)>0
    assert all(e.content for e in c['store'].episodes.values())
    assert c['audit'].verify()['ok']
finally:
    bootstrap.close_composition(c)
"""
                .replace("BACKUP_PATH", repr(backup))
            )
            compose("exec", "-T", "api", "python", "-c", restore)
            report["checks"].append("pg-dump-pg-restore-decrypt-reopen-audit-chain")
            current_check = "actual-api-worker-health-probes"
            for service in ("api", "worker"):
                compose("exec", "-T", service, "python", "healthcheck.py", service)
            report["checks"].append("actual-api-worker-health-probes")
            current_check = "concurrent-search-perf"

            def search(_):
                begin = time.perf_counter()
                assert client.request("POST", "/v1/search", {"query": "MetaMemory"})["items"]
                return (time.perf_counter() - begin) * 1000

            with ThreadPoolExecutor(max_workers=4) as pool:
                latencies = sorted(pool.map(search, range(20)))
            report.update(
                ok=True,
                queries=20,
                concurrency=4,
                search_p95_ms=round(latencies[18], 2),
                boundary="Two actual repository documents; this is not a deployment SLO or semantic-quality score.",
            )
        except BaseException as exc:
            # 失败即报出所在检查名 + 部分报告（CI 日志可定位；报告不落盘防误用）
            report.update(ok=False, failed_check=current_check)
            print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)
            raise RuntimeError(f"验收检查失败于 [{current_check}]: {exc}") from exc
        finally:
            compose("down", "--volumes", "--remove-orphans")
    target = Path(args.out).resolve()
    if target.is_relative_to(ROOT):
        raise ValueError("验收报告不得写入代码目录")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
