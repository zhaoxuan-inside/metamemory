"""独立 API/Worker 进程、终止重启与备份恢复，使用真实 TCP、文件和项目文档。"""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from common import CODE_ROOT, REPO_ROOT


class TestSeparateProcesses(unittest.TestCase):
    def test_cli_processes_accept_process_and_restore_encrypted_original(self):
        import bootstrap
        from metamemory.config import MetaMemoryConfig, StorageConfig

        with TemporaryDirectory(prefix="metamemory-process-") as directory:
            root = Path(directory)
            config = root / "config.json"
            data_dir = root / "data"
            config.write_text(json.dumps({"storage": {"data_dir": str(data_dir)}, "processing": {"mode": "model"}}))
            # The test supplies its own deployment context rather than inheriting developer credentials.
            env = {k: v for k, v in os.environ.items() if not k.startswith(("METAMEMORY_", "MM_"))}
            cli = [sys.executable, str(CODE_ROOT / "bootstrap.py"), "--config", str(config)]
            key = subprocess.check_output(
                cli + ["--create-key", "--tenant", "t1", "--domain", "d1"], env=env, text=True
            ).strip()
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            processes = []
            logs = (root / "services.log").open("w+")
            try:
                for args in (["--role", "worker"], ["--role", "api", "--port", str(port)]):
                    processes.append(subprocess.Popen(cli + args, env=env, stdout=logs, stderr=logs))
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

                def request(path, body=None, authenticate=True):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}" + path,
                        data=json.dumps(body).encode() if body is not None else None,
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": "Bearer " + key if authenticate else "",
                        },
                    )
                    try:
                        response = opener.open(req, timeout=5)
                    except urllib.error.HTTPError as exc:
                        response = exc
                    with response:
                        return response.status, json.loads(response.read())

                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    try:
                        if request("/health/live", authenticate=False)[0] == 200:
                            break
                    except urllib.error.URLError:
                        time.sleep(0.03)
                self.assertEqual(request("/v1/search", {"query": "MetaMemory"}, authenticate=False)[0], 401)
                document = (REPO_ROOT / "README.md").read_text()
                status, accepted = request(
                    "/v1/memories",
                    {
                        "source_uri": "repo://README.md",
                        "content": document,
                        "actor": "admin",
                        "occurred_at": datetime.now(UTC).isoformat(),
                    },
                )
                self.assertEqual(status, 202)
                deadline = time.monotonic() + 60  # 慢 PG/CI 慢载下 worker 完成窗口（对齐 harness 其他预算）
                while time.monotonic() < deadline:
                    _, task = request("/v1/tasks/" + accepted["task_id"])
                    if task["status"] in ("failed", "succeeded", "partial"):
                        break
                    time.sleep(0.03)
                self.assertEqual(task["status"], "failed")  # no real gateway was configured
                status, health = request("/health/ready", authenticate=False)
                self.assertEqual(status, 503)
                self.assertTrue(health["worker"])
                self.assertFalse(health["inference_configured"])
                self.assertTrue(all(p.poll() is None for p in processes))
            finally:
                for process in processes:
                    process.terminate()
                for process in processes:
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                logs.close()
            self.assertTrue(
                all(p.returncode == 0 for p in processes),
                {"exit_codes": [p.returncode for p in processes], "logs": (root / "services.log").read_text()},
            )
            backup = Path(subprocess.check_output(cli + ["--backup"], env=env, text=True).strip())
            restored = root / "restored"
            restored.mkdir()
            shutil.copy2(backup, restored / "metamemory.db")
            shutil.copytree(data_dir / "keys", restored / "keys")
            comp = bootstrap.build_composition(config=MetaMemoryConfig(storage=StorageConfig(data_dir=str(restored))))
            try:
                self.assertEqual(next(iter(comp["store"].episodes.values())).content, document)
                self.assertEqual(comp["journal"].load_task(accepted["task_id"])["status"], "failed")
                self.assertIsNotNone(comp["keys"].authenticate(key))
            finally:
                bootstrap.close_composition(comp)
