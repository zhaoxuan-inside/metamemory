"""推理路由（M1）：多端点池 + 任务绑定 + 熔断 + 显式失败，契约与 GatewayProvider 等价。

ADR-006 废止（v1.1 §2）：降级只允许显式声明——pool/fallback 属同一 binding，
模型随 binding 走（fallback 换模型 = 另立 binding，不存在静默换模）；
未配置/全路不可用/坏响应 = 经 error_factory 显式失败（影子期注入框架
DependencyError 即与旧契约异常同类型），不静默降质。
transport 注入以便单测；生产 transport 为 OpenAI 兼容 HTTP（base_url 含 /v1，
内部直连绕过环境代理，与 GatewayProvider 一致）。
"""

from __future__ import annotations

import json
import math
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass


class ConfigError(Exception):
    """构造期配置错误：端点缺失 / QoS 非法（配置矛盾，build 时 fail-closed）。"""


class RouterDependencyError(Exception):
    """运行期显式失败的默认类型（error_factory 可替换为框架 DependencyError）。"""


@dataclass(frozen=True)
class Endpoint:
    """推理端点连接面：地址 + 凭证 + QoS 档（模型随 TaskBinding 走）。"""

    name: str
    base_url: str
    api_key: str = ""
    qos: str = "offline"
    timeout_seconds: int = 60


@dataclass(frozen=True)
class TaskBinding:
    """任务绑定：任务族 → 模型 + 端点池 + 显式 fallback（同模型同池语义）。"""

    task: str
    model: str
    pool: tuple[str, ...]
    fallback: tuple[str, ...] = ()
    qos: str = "offline"


class CircuitBreaker:
    """端点熔断：连续失败达阈值即打开，冷却后半开试一次；成功复位。"""

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}
        self._lock = threading.Lock()

    def allow(self, name: str) -> bool:
        with self._lock:
            opened = self._opened_at.get(name)
            if opened is None:
                return True
            if self._clock() - opened >= self._cooldown:
                del self._opened_at[name]  # 半开：放行一次试探
                self._failures[name] = self._threshold - 1
                return True
            return False

    def record_success(self, name: str) -> None:
        with self._lock:
            self._failures.pop(name, None)
            self._opened_at.pop(name, None)

    def record_failure(self, name: str) -> None:
        with self._lock:
            failures = self._failures.get(name, 0) + 1
            self._failures[name] = failures
            if failures >= self._threshold:
                self._opened_at[name] = self._clock()

    def is_open(self, name: str) -> bool:
        with self._lock:
            return name in self._opened_at


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _build_payload(request: dict) -> tuple[str, dict]:
    """OpenAI 兼容请求体（纯函数）：路径 + payload；模型由 dispatch 注入 request。

    temperature 默认 0.2 与 GatewayProvider 一致；base_url 已含 /v1。
    """
    if request.get("task") == "embed":
        return "/embeddings", {"model": request["model"], "input": request["texts"]}
    return "/chat/completions", {
        "model": request["model"],
        "messages": [{"role": "user", "content": request.get("prompt", "")}],
        "temperature": request.get("temperature", 0.2),
    }


def _http_transport(endpoint: Endpoint, request: dict) -> dict:
    """生产 transport：OpenAI 兼容 chat/completions 与 embeddings（内部直连绕代理）。"""
    path, payload = _build_payload(request)
    req = urllib.request.Request(
        endpoint.base_url.rstrip("/") + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {endpoint.api_key}"} if endpoint.api_key else {}),
        },
        method="POST",
    )
    try:
        with _OPENER.open(req, timeout=endpoint.timeout_seconds) as resp:
            parsed: dict = json.loads(resp.read().decode("utf-8"))
            return parsed
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        raise OSError(f"{type(exc).__name__}: {exc}") from exc


class RouterProvider:
    """实现既有 InferenceProvider 协议面（complete/embed/embedding_model/model）。

    选择顺序 = binding.pool + binding.fallback；熔断打开的端点跳过；
    chat 族任务缺省落 "chat" 绑定（GatewayProvider 对任意任务同模型语义）；
    embed/rerank 需显式绑定（未配置=运行期显式错误，不静默借用 chat 模型）。
    """

    def __init__(
        self,
        endpoints: dict[str, Endpoint],
        bindings: dict[str, TaskBinding],
        default_task: str = "chat",
        transport: Callable[[Endpoint, dict], dict] | None = None,
        breaker: CircuitBreaker | None = None,
        on_usage: Callable[[str, str, int | None], None] | None = None,
        error_factory: Callable[[str], Exception] | None = None,
    ) -> None:
        for binding in bindings.values():
            for name in binding.pool + binding.fallback:
                if name not in endpoints:
                    raise ConfigError(f"binding {binding.task}: unknown endpoint {name}")
            if binding.qos not in ("online", "offline"):
                raise ConfigError(f"binding {binding.task}: invalid qos {binding.qos!r}")
        self._endpoints = dict(endpoints)
        self._bindings = dict(bindings)
        self._default_task = default_task
        self._transport = transport or _http_transport
        self._breaker = breaker or CircuitBreaker()
        self._on_usage = on_usage
        self._error = error_factory or (lambda message: RouterDependencyError(message))
        self.last_embedding_tokens: int | None = None

    def _binding(self, task: str | None, allow_chat_fallback: bool = True) -> TaskBinding:
        """任务绑定：精确命中 → 缺省任务绑定兜底（GatewayProvider 任意任务同模型语义）。

        allow_chat_fallback=False 用于 embed/rerank 等需显式绑定的任务（不静默借用 chat 模型）。
        """
        key = task or self._default_task
        binding = self._bindings.get(key)
        if binding is None and allow_chat_fallback:
            binding = self._bindings.get(self._default_task)
        if binding is None:
            raise self._error(f"router_unconfigured: no binding for task {task!r}")
        return binding

    def _dispatch(self, binding: TaskBinding, request: dict) -> dict:
        attempts: list[str] = []
        for name in binding.pool + binding.fallback:
            if not self._breaker.allow(name):
                attempts.append(f"{name}: breaker_open")
                continue
            try:
                response = self._transport(self._endpoints[name], {**request, "model": binding.model})
            except Exception as exc:  # 网络/HTTP 失败：记熔断并尝试下一路
                self._breaker.record_failure(name)
                attempts.append(f"{name}: {type(exc).__name__}: {exc}")
                continue
            self._breaker.record_success(name)
            if self._on_usage is not None:
                self._on_usage(binding.task, name, self._safe_tokens(response))
            return response
        raise self._error(f"router_no_healthy_endpoint task={binding.task} attempts={attempts}")

    @staticmethod
    def _safe_tokens(response: dict) -> int | None:
        usage = response.get("usage") if isinstance(response, dict) else None
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        return int(tokens) if isinstance(tokens, int) else None

    def complete(self, request: dict) -> dict:
        """chat 补全（task 标记用于绑定选择），响应契约与 GatewayProvider 一致。"""
        binding = self._binding(request.get("task"))
        raw = self._dispatch(binding, {**request})
        try:
            text = raw["choices"][0]["message"]["content"]
            usage = raw.get("usage", {})
        except (KeyError, IndexError, TypeError) as exc:
            raise self._error(f"router_bad_response: {exc}") from exc
        return {
            "text": text,
            "tokens": int(usage.get("total_tokens", 0)),
            "provider": "router",
            "model": binding.model,
        }

    def embed(self, texts: list[str]) -> list[list[float]]:
        """批量向量：POST /embeddings；校验与 last_embedding_tokens 语义同 GatewayProvider。"""
        binding = self._binding("embed", allow_chat_fallback=False)
        raw = self._dispatch(binding, {"task": "embed", "texts": list(texts)})
        try:
            ordered = sorted(raw["data"], key=lambda item: item["index"])
            vectors = [item["embedding"] for item in ordered]
            if [item["index"] for item in ordered] != list(range(len(texts))):
                raise ValueError("embedding 响应缺项或索引重复")
            if not vectors or any(
                not v
                or not isinstance(v, list)
                or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in v)
                for v in vectors
            ):
                raise ValueError("embedding 响应包含非法向量")
            if len({len(v) for v in vectors}) != 1:
                raise ValueError("embedding 维度不一致")
        except (KeyError, TypeError, ValueError) as exc:
            raise self._error(f"router_bad_response: {exc}") from exc
        tokens = raw.get("usage", {}).get("total_tokens", raw.get("usage", {}).get("prompt_tokens"))
        self.last_embedding_tokens = int(tokens) if tokens is not None else None
        return vectors

    @property
    def embedding_model(self) -> str:
        binding = self._bindings.get("embed")
        return binding.model if binding else ""

    @property
    def rerank_model(self) -> str:
        binding = self._bindings.get("rerank")
        return binding.model if binding else ""

    @property
    def model(self) -> str:
        binding = self._bindings.get("chat") or self._bindings.get(self._default_task)
        return binding.model if binding else ""
