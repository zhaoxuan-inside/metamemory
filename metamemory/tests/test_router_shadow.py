"""Router 影子等价验收（M1，v1.1 §13 B 类）：与 GatewayProvider 契约等价。

无替身纪律（README）：双方经**真实回环 HTTP 服务**（真实 TCP + urllib）驱动生产
transport——gateway 走自身 _post/opener，router 走 _http_transport，仅响应内容由
服务端给定（服务端=测试装置，非任何组件替身）。等价面：
- complete → {"text", "tokens", "model"}（provider 字段为来源标记，允许不同）；
- embed → 向量列表 + last_embedding_tokens；temperature 默认 0.2；rerank 用 rerank_model；
- 未配置/坏响应/网络故障 → 同一异常类（error_factory 注入框架 DependencyError）。
"""

import json
import logging
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import common  # noqa: F401  独立运行的路径引导

from metamemory.platform import build_router_from_config
from metamemory_framework.adapters.inference import GatewayProvider
from metamemory_framework.container.policy import DependencyError

CHAT_RESPONSE = {"choices": [{"message": {"content": "你好"}}], "usage": {"total_tokens": 11}}
EMBED_RESPONSE = {
    "data": [{"index": 0, "embedding": [0.5, -0.5]}, {"index": 1, "embedding": [1.0, 2.0]}],
    "usage": {"total_tokens": 9},
}


class _OpenAIStub(BaseHTTPRequestHandler):
    """真实回环 HTTP 服务（测试装置）：按路径返回给定 OpenAI 形状 JSON。"""

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.server.requests.append(json.loads(self.rfile.read(length) or b"{}"))
        if self.path.endswith("/chat/completions"):
            payload = self.server.chat_payload
        elif self.path.endswith("/embeddings"):
            payload = self.server.embed_payload
        else:
            payload = {"error": "not found"}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        # 真实实现：请求日志进 debug 通道（测试输出保持干净，审计无空实现）
        logging.getLogger(__name__).debug("shadow-http: " + format % args)


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class ShadowBase(unittest.TestCase):
    def start_server(self, chat_payload=CHAT_RESPONSE, embed_payload=EMBED_RESPONSE):
        server = HTTPServer(("127.0.0.1", 0), _OpenAIStub)
        server.requests = []
        server.chat_payload = chat_payload
        server.embed_payload = embed_payload
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        base = f"http://127.0.0.1:{server.server_address[1]}/v1"
        gateway = GatewayProvider(
            base_url=base, api_key="sk-test", model="m1", embedding_model="e1", rerank_model="r1", timeout_seconds=5
        )
        section = {**SECTION, "base_url": base}
        router = build_router_from_config(section, error_factory=DependencyError)  # 生产 transport，真实网络
        return gateway, router, server.requests

    def start_dead_endpoint(self):
        port = free_port()  # 无监听端口 → 真实连接拒绝
        base = f"http://127.0.0.1:{port}/v1"
        gateway = GatewayProvider(base_url=base, model="m1", timeout_seconds=2)
        router = build_router_from_config(
            {"base_url": base, "model": "m1", "timeout_seconds": 2}, error_factory=DependencyError
        )
        return gateway, router


SECTION = {"model": "m1", "embedding_model": "e1", "rerank_model": "r1", "timeout_seconds": 5}


class TestCompleteEquivalence(ShadowBase):
    def test_same_text_tokens_model(self):
        gateway, router, _ = self.start_server()
        old = gateway.complete({"task": "extract", "prompt": "hi"})
        new = router.complete({"task": "extract", "prompt": "hi"})
        self.assertEqual(old["text"], new["text"])
        self.assertEqual(old["tokens"], new["tokens"])
        self.assertEqual(old["model"], new["model"])
        self.assertEqual(new["provider"], "router")  # 来源标记按实现区分

    def test_same_real_payloads(self):
        gateway, router, requests = self.start_server()
        gateway.complete({"task": "extract", "prompt": "hi"})
        router.complete({"task": "extract", "prompt": "hi"})
        gateway_payload, router_payload = requests[0], requests[1]
        self.assertEqual(gateway_payload["messages"], router_payload["messages"])
        self.assertEqual(gateway_payload["model"], router_payload["model"])
        self.assertEqual(gateway_payload["temperature"], router_payload["temperature"])
        self.assertEqual(router_payload["temperature"], 0.2)  # 真实 payload 上的默认值

    def test_same_rerank_model_binding(self):
        gateway, router, requests = self.start_server()
        gateway.complete({"task": "rerank", "prompt": "hi"})
        router.complete({"task": "rerank", "prompt": "hi"})
        self.assertEqual(requests[0]["model"], "r1")
        self.assertEqual(requests[1]["model"], "r1")

    def test_contract_face_matches(self):
        gateway, router, _ = self.start_server()
        self.assertEqual(router.model, gateway.model)
        self.assertEqual(router.embedding_model, gateway.embedding_model)
        self.assertEqual(router.rerank_model, gateway.rerank_model)


class TestEmbedEquivalence(ShadowBase):
    def test_same_vectors_and_token_metering(self):
        gateway, router, _ = self.start_server()
        old = gateway.embed(["甲", "乙"])
        new = router.embed(["甲", "乙"])
        self.assertEqual(old, new)
        self.assertEqual(gateway.last_embedding_tokens, router.last_embedding_tokens)
        self.assertEqual(router.last_embedding_tokens, 9)


class TestErrorEquivalence(ShadowBase):
    def assert_both_dependency_error(self, old_call, new_call):
        with self.assertRaises(DependencyError) as old_ctx:
            old_call()
        with self.assertRaises(DependencyError) as new_ctx:
            new_call()
        return old_ctx.exception, new_ctx.exception

    def test_unconfigured_same_dependency_error(self):
        gateway = GatewayProvider()
        router = build_router_from_config({}, error_factory=DependencyError)
        old, new = self.assert_both_dependency_error(
            lambda: gateway.complete({"task": "extract", "prompt": "hi"}),
            lambda: router.complete({"task": "extract", "prompt": "hi"}),
        )
        self.assertIn("unconfigured", str(old))
        self.assertIn("unconfigured", str(new))

    def test_embed_unconfigured_same_dependency_error(self):
        gateway = GatewayProvider(base_url="http://127.0.0.1:9/v1", model="m1")
        router = build_router_from_config(
            {"base_url": "http://127.0.0.1:9/v1", "model": "m1"}, error_factory=DependencyError
        )
        old, new = self.assert_both_dependency_error(
            lambda: gateway.embed(["x"]), lambda: router.embed(["x"])
        )
        self.assertIn("unconfigured", str(old))
        self.assertIn("unconfigured", str(new))

    def test_bad_response_same_dependency_error(self):
        gateway, router, _ = self.start_server(chat_payload={"nope": 1})
        old, new = self.assert_both_dependency_error(
            lambda: gateway.complete({"task": "extract"}), lambda: router.complete({"task": "extract"})
        )
        self.assertIn("bad_response", str(old))
        self.assertIn("bad_response", str(new))

    def test_network_failure_same_dependency_error(self):
        gateway, router = self.start_dead_endpoint()  # 真实连接拒绝
        old, new = self.assert_both_dependency_error(
            lambda: gateway.complete({"task": "extract"}), lambda: router.complete({"task": "extract"})
        )
        self.assertIn("gateway_error", str(old))
        self.assertIn("router_no_healthy_endpoint", str(new))


if __name__ == "__main__":
    unittest.main()
