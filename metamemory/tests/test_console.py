"""控制台通过真实 HTTP API 工作，不持有第二套数据库或引擎。"""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from common import REPO_ROOT, HttpIntegrationCase
from metamemory_console.server import ConsoleApp, make_handler


class TestConsole(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.console = ConsoleApp(self.base)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.console))
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.console_base = f"http://127.0.0.1:{self.httpd.server_port}"

        def shutdown():
            self.httpd.shutdown()
            self.httpd.server_close()
            thread.join(timeout=3)

        self.addCleanup(shutdown)

    def console_request(self, path, body=None, authenticated=True):
        request = urllib.request.Request(
            self.console_base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.api_key if authenticated else "",
            },
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            response = opener.open(request, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            body = response.read()
            return response.status, json.loads(body) if "json" in response.headers["Content-Type"] else body

    def test_authentication_required_and_static_page_has_login(self):
        status, _ = self.console_request("/api/state", authenticated=False)
        self.assertEqual(status, 401)
        status, body = self.console_request("/", authenticated=False)
        self.assertEqual(status, 200)
        self.assertIn(b"id=\"api-key\"", body)  # 登录输入框（设计系统重做后的标识符）

    def test_state_uses_api_database_and_redacts_credentials(self):
        self.seed_entry()
        status, state = self.console_request("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["store"]["entries"], 1)
        self.assertEqual(state["config"], {})
        serialized = json.dumps(state)
        self.assertNotIn(self.api_key, serialized)
        self.assertNotIn("api_key", serialized)
        self.assertNotIn("webhook_secret", serialized)
        self.assertIn("profile", state)
        self.assertIsNone(state["eval"])
        self.assertFalse(hasattr(self.console, "composition"))

    def test_write_is_accepted_then_processed_by_real_worker(self):
        self.composition["config"]["processing"]["mode"] = "model"
        status, out = self.console_request("/api/memories", {"content": (REPO_ROOT / "README.md").read_text()})
        self.assertEqual(status, 202)
        status, detail = self.console_request("/api/tasks/" + out["task_id"])
        self.assertEqual(detail["status"], "pending")
        self.composition["worker"].start()
        import time

        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            _, detail = self.console_request("/api/tasks/" + out["task_id"])
            if detail["status"] == "failed":
                break
            time.sleep(0.02)
        self.assertEqual(detail["status"], "failed")  # 未配置真实模型，必须失败

    def test_config_cannot_claim_hot_applied(self):
        status, result = self.console_request("/api/config", {"recall": {"top_k": 3}})
        self.assertEqual(status, 409)
        self.assertEqual(result["error"], "RESTART_REQUIRED")
