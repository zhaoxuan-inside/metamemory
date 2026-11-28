"""平台支撑层（v1.1 §8，M1 骨架）：推理路由 + 提示词管理。

零仓库内依赖（纯 stdlib），作为底座被记忆能力层与编排层调用；
沙箱/安全/限流随 M4 落位。
"""

from .factory import build_router_from_config
from .prompts import PromptError, PromptRef, PromptRegistry, PromptTemplate
from .router import (
    CircuitBreaker,
    ConfigError,
    Endpoint,
    RouterDependencyError,
    RouterProvider,
    TaskBinding,
)

__all__ = [
    "build_router_from_config",
    "PromptError",
    "PromptRef",
    "PromptRegistry",
    "PromptTemplate",
    "CircuitBreaker",
    "ConfigError",
    "Endpoint",
    "RouterDependencyError",
    "RouterProvider",
    "TaskBinding",
]
