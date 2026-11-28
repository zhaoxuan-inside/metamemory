"""推理路由装配（M1 影子接线）：MetaMemoryConfig.inference 段 → RouterProvider。

影子并行（v1.1 §13 B 类）：与 GatewayProvider 同配置同契约，等价性由
test_router_shadow 固化（异常类型经 error_factory 注入框架 DependencyError）；
bootstrap 实际切换随 M2 执行（kill-switch 语义）。

新增可选配置键（0.0.x 可变）：
- endpoints: [{name, base_url, api_key, qos, timeout_seconds}] —— 多端点池；
  缺省 = 单端点 primary（取 base_url/api_key）。
- routing: {task: {pool: [...], fallback: [...], qos}} —— 任务级路由；
  缺省 = 全部 chat 族任务走 model 绑定，embed/rerank 各自绑定（未配置 = 运行期显式错误）。
"""

from __future__ import annotations

from .router import Endpoint, RouterProvider, TaskBinding

CHAT_TASKS = ("chat", "extract", "nli", "summary", "agent-context")


def build_router_from_config(
    section: dict,
    transport=None,
    error_factory=None,
    breaker=None,
) -> RouterProvider:
    """从 inference 配置段装配 RouterProvider（组合根用，签名对齐 load_provider）。

    未配置（无 base_url/model）不拒绝构造——运行期 complete/embed 显式报错，
    与 GatewayProvider 的调用期报错语义等价。
    """
    endpoints: dict[str, Endpoint] = {}
    default_timeout = int(section.get("timeout_seconds", 60))
    for item in section.get("endpoints") or []:
        endpoints[item["name"]] = Endpoint(
            item["name"],
            item.get("base_url", ""),
            item.get("api_key", ""),
            item.get("qos", "offline"),
            int(item.get("timeout_seconds", default_timeout)),
        )
    if not endpoints and section.get("base_url"):
        endpoints["primary"] = Endpoint(
            "primary", section["base_url"], section.get("api_key", ""), "online", default_timeout
        )

    routing = section.get("routing") or {}
    bindings: dict[str, TaskBinding] = {}
    model = section.get("model", "")
    if model and "primary" in endpoints:
        chat = routing.get("chat") or {}
        bindings["chat"] = TaskBinding(
            "chat",
            model,
            tuple(chat.get("pool", ("primary",))),
            tuple(chat.get("fallback", ())),
            chat.get("qos", "online"),
        )
        for task in CHAT_TASKS[1:]:
            spec = routing.get(task)
            if spec:  # 任务级覆盖：可换池/换模型（显式声明）
                bindings[task] = TaskBinding(
                    task, spec.get("model", model), tuple(spec.get("pool", ("primary",))),
                    tuple(spec.get("fallback", ())), spec.get("qos", "offline")
                )
    if section.get("embedding_model"):
        spec = routing.get("embed") or {}
        bindings["embed"] = TaskBinding(
            "embed",
            section["embedding_model"],
            tuple(spec.get("pool", ("primary",))),
            tuple(spec.get("fallback", ())),
            spec.get("qos", "offline"),
        )
    if section.get("rerank_model"):
        spec = routing.get("rerank") or {}
        bindings["rerank"] = TaskBinding(
            "rerank",
            section["rerank_model"],
            tuple(spec.get("pool", ("primary",))),
            tuple(spec.get("fallback", ())),
            spec.get("qos", "offline"),
        )
    return RouterProvider(
        endpoints, bindings, default_task="chat", transport=transport, breaker=breaker,
        error_factory=error_factory,
    )
