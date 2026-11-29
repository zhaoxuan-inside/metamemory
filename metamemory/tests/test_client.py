"""客户端实际 HTTP、持久重试和源文件采集；无网络/存储替身。"""

from pathlib import Path

from common import REPO_ROOT, HttpIntegrationCase, skip_on_pg

from metamemory_client.capture import capture, file_event, hook
from metamemory_client.config import ClientConfig
from metamemory_client.http import MemoryClient
from metamemory_client.outbox import CaptureOutbox


class TestMemoryClient(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        root = Path(self._tmp.name)
        key_file = root / "api-key"
        key_file.write_text(self.api_key)
        self.client = MemoryClient(
            ClientConfig(url=self.base, api_key_file=str(key_file), data_dir=str(root / "client-data"))
        )
        self.composition["worker"].start()

    def test_actual_file_capture_wait_and_recall(self):
        result = capture(self.client, file_event(REPO_ROOT / "README.md"))
        self.assertTrue(result["stored_remote"])
        task = self.client.wait(result["task_id"], timeout=10)
        self.assertEqual(task["status"], "succeeded")
        self.assertNotIn("params", task)
        self.assertNotIn("output", task)
        self.assertTrue(all(set(step) == {"status", "error"} for step in task["steps"].values()))
        reply = self.client.request("POST", "/v1/context", {"query": "MetaMemory"})
        self.assertTrue(reply["items"])
        self.assertEqual(reply["items"][0]["processing"]["verification"], "verbatim_only")
        replay = capture(self.client, file_event(REPO_ROOT / "README.md"))
        self.assertEqual(replay["task_id"], result["task_id"])

    @skip_on_pg()
    def test_database_fault_queues_then_replays_real_capture(self):
        db = self.composition["db"]
        db.execute(
            "CREATE TRIGGER reject_client_task BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABOR"
            "T,'temporarily unavailable'); END"
        )
        result = capture(self.client, file_event(REPO_ROOT / "README.md"))
        self.assertEqual(result["state"], "pending")
        self.assertFalse(result["stored_remote"])
        self.assertEqual(len(self.store.episodes), 0)
        db.execute("DROP TRIGGER reject_client_task")
        results = CaptureOutbox(self.client.config).flush(self.client)
        self.assertEqual(results[0]["state"], "accepted")
        self.assertEqual(self.client.wait(results[0]["task_id"], timeout=10)["status"], "succeeded")

    def test_prompt_hook_retrieves_actual_memory(self):
        result = capture(self.client, file_event(REPO_ROOT / "README.md"))
        self.client.wait(result["task_id"], timeout=10)
        response = hook(
            self.client, {"hook_event_name": "UserPromptSubmit", "prompt": "MetaMemory", "cwd": str(REPO_ROOT)}
        )
        self.assertIn("MetaMemory", response["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(response["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")

    def test_secret_files_are_not_captured(self):
        path = Path(self._tmp.name) / ".env"
        path.write_text("not-a-business-document")
        with self.assertRaises(ValueError):
            file_event(path)
