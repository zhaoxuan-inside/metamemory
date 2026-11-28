"""推理路由单测（M1）：构造期校验、池内切换、显式 fallback、熔断、显式失败、计量回调、契约面。"""

import unittest

import common  # noqa: F401  独立运行的路径引导

from metamemory.platform import (
    CircuitBreaker,
    ConfigError,
    Endpoint,
    RouterDependencyError,
    RouterProvider,
    TaskBinding,
)
from metamemory.platform.router import _build_payload


class TestPayloadBuilder(unittest.TestCase):
    def test_chat_default_temperature_and_model(self):
        path, payload = _build_payload({"task": "extract", "prompt": "hi", "model": "m1"})
        self.assertEqual(path, "/chat/completions")
        self.assertEqual(payload["temperature"], 0.2)  # 与 GatewayProvider 默认一致
        self.assertEqual(payload["model"], "m1")
        self.assertEqual(payload["messages"][0]["content"], "hi")

    def test_temperature_override(self):
        _, payload = _build_payload({"task": "extract", "prompt": "hi", "model": "m1", "temperature": 0.7})
        self.assertEqual(payload["temperature"], 0.7)

    def test_embed_payload(self):
        path, payload = _build_payload({"task": "embed", "texts": ["a", "b"], "model": "e1"})
        self.assertEqual(path, "/embeddings")
        self.assertEqual(payload["input"], ["a", "b"])
        self.assertEqual(payload["model"], "e1")


def make_provider(transport, **kwargs):
    endpoints = {
        "a": Endpoint("a", "http://a"),
        "b": Endpoint("b", "http://b"),
    }
    bindings = {"extract": TaskBinding("extract", "m1", pool=("a",), fallback=("b",))}
    return RouterProvider(
        endpoints, bindings, default_task="extract", transport=transport, **kwargs
    )


class TestConfigValidation(unittest.TestCase):
    def test_unknown_endpoint_rejected(self):
        with self.assertRaises(ConfigError):
            RouterProvider({}, {"t": TaskBinding("t", "m", pool=("x",))})

    def test_invalid_qos_rejected(self):
        endpoints = {"a": Endpoint("a", "http://a")}
        with self.assertRaises(ConfigError):
            RouterProvider(endpoints, {"t": TaskBinding("t", "m", pool=("a",), qos="batch")})

    def test_embed_only_provider_constructs(self):
        # 旧契约：只配置嵌入也允许构造，调用期才显式报错
        provider = RouterProvider(
            {"e": Endpoint("e", "http://e")},
            {"embed": TaskBinding("embed", "emb", pool=("e",))},
            transport=lambda e, r: {"data": [{"index": 0, "embedding": [0.1]}]},
        )
        self.assertEqual(provider.embed(["x"]), [[0.1]])


class TestRouting(unittest.TestCase):
    def test_pool_order_and_success(self):
        calls = []

        def transport(endpoint, request):
            calls.append((endpoint.name, request["model"]))
            return {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 7}}

        provider = make_provider(transport)
        response = provider.complete({"task": "extract", "prompt": "hi"})
        self.assertEqual(response["text"], "ok")
        self.assertEqual(response["model"], "m1")  # 模型随 binding
        self.assertEqual(response["provider"], "router")
        self.assertEqual(calls, [("a", "m1")])

    def test_unknown_task_falls_back_to_default_binding(self):
        # GatewayProvider 语义：任意 chat 族任务同模型（默认绑定兜底）
        provider = make_provider(lambda e, r: {"choices": [{"message": {"content": "ok"}}]})
        response = provider.complete({"task": "some-new-task", "prompt": "hi"})
        self.assertEqual(response["model"], "m1")

    def test_fallback_after_pool_failure(self):
        calls = []

        def transport(endpoint, request):
            calls.append(endpoint.name)
            if endpoint.name == "a":
                raise OSError("down")
            return {"choices": [{"message": {"content": "ok"}}]}

        provider = make_provider(transport)
        self.assertEqual(provider.complete({"task": "extract"})["text"], "ok")
        self.assertEqual(calls, ["a", "b"])  # 显式声明的同 binding fallback

    def test_exhausted_routes_fail_explicitly(self):
        def transport(endpoint, request):
            raise OSError("down")

        provider = make_provider(transport)
        with self.assertRaises(RouterDependencyError) as ctx:
            provider.complete({"task": "extract"})
        message = str(ctx.exception)
        self.assertIn("task=extract", message)
        self.assertIn("OSError", message)  # 尝试明细入异常（显式失败，不静默）

    def test_no_binding_fails_explicitly_via_error_factory(self):
        provider = make_provider(lambda e, r: {"choices": [{"message": {"content": "ok"}}]})
        with self.assertRaises(RouterDependencyError):
            provider.embed(["x"])  # embed 未配置绑定：显式错误，不静默借用 chat 模型

    def test_usage_metering_callback(self):
        usage = []

        def transport(endpoint, request):
            return {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 42}}

        def record(task, name, tokens):
            usage.append((task, name, tokens))

        provider = make_provider(transport, on_usage=record)
        provider.complete({"task": "extract"})
        self.assertEqual(usage, [("extract", "a", 42)])

    def test_bad_response_shape_explicit(self):
        provider = make_provider(lambda e, r: {"nope": 1})
        with self.assertRaises(RouterDependencyError) as ctx:
            provider.complete({"task": "extract"})
        self.assertIn("router_bad_response", str(ctx.exception))


class TestCircuitBreaker(unittest.TestCase):
    def test_opens_after_threshold_and_excludes_endpoint(self):
        calls = []

        def transport(endpoint, request):
            calls.append(endpoint.name)
            if endpoint.name == "a":
                raise OSError("down")
            return {"choices": [{"message": {"content": "ok"}}]}

        provider = make_provider(transport)
        for _ in range(3):  # a 连续失败 3 次 → 熔断打开
            provider.complete({"task": "extract"})
        self.assertEqual(calls.count("a"), 3)
        calls.clear()
        provider.complete({"task": "extract"})  # a 被熔断跳过，直接走 b
        self.assertEqual(calls, ["b"])

    def test_half_open_after_cooldown(self):
        now = [100.0]

        def transport(endpoint, request):
            if endpoint.name == "a":
                raise OSError("down")
            return {"choices": [{"message": {"content": "ok"}}]}

        breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=10.0, clock=lambda: now[0])
        provider = make_provider(transport, breaker=breaker)
        provider.complete({"task": "extract"})  # a 失败一次 → 打开
        self.assertTrue(breaker.is_open("a"))
        now[0] = 111.0  # 冷却结束 → 半开放行
        self.assertTrue(breaker.allow("a"))
        breaker.record_success("a")
        self.assertFalse(breaker.is_open("a"))


class TestEmbedPath(unittest.TestCase):
    def test_embed_binding_vectors_and_tokens(self):
        endpoints = {"e": Endpoint("e", "http://e")}
        bindings = {"embed": TaskBinding("embed", "emb-1", pool=("e",))}
        seen = []

        def transport(endpoint, request):
            seen.append(request)
            return {"data": [{"index": 0, "embedding": [0.1, 0.2]}], "usage": {"total_tokens": 3}}

        provider = RouterProvider(endpoints, bindings, transport=transport)
        vectors = provider.embed(["hello"])
        self.assertEqual(vectors, [[0.1, 0.2]])
        self.assertEqual(seen[0]["model"], "emb-1")  # 嵌入模型随 binding
        self.assertEqual(provider.last_embedding_tokens, 3)
        self.assertEqual(provider.embedding_model, "emb-1")

    def test_embed_bad_vector_explicit(self):
        provider = RouterProvider(
            {"e": Endpoint("e", "http://e")},
            {"embed": TaskBinding("embed", "emb-1", pool=("e",))},
            transport=lambda e, r: {"data": [{"index": 0, "embedding": [0.1, None]}]},
        )
        with self.assertRaises(RouterDependencyError):
            provider.embed(["hello"])


if __name__ == "__main__":
    unittest.main()
