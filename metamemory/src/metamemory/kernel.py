"""组合根内核（ADR-007）：类型化 Kernel + 能力包拓扑安装。

R2 落地：composition dict → Kernel dataclass。既有调用方的 ``composition["x"]``
读取经映射垫片继续工作（绞杀式迁移），新代码一律用属性访问；
R4 物理归位后垫片退役。

包安装（install_packs）：按 PackSpec.requires 拓扑序逐包 install——
装 schema → 构造包私有服务 → 登记 capability。require 无供给/环 = 启动期拒绝。
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any

from metamemory_framework.pack import PackSpec, check_requirements


@dataclass
class PackInstance:
    """已安装包：spec + 包私有服务（capability id → 句柄）。"""

    spec: PackSpec
    services: dict[str, Any] = field(default_factory=dict)


@dataclass
class Kernel:
    """类型化组合根：基底服务为具名字段，包经 packs 登记。"""

    config: dict[str, Any]
    profile: str
    db_path: str
    db: Any
    store: Any
    engine: Any
    registry: Any
    journal: Any
    audit: Any
    metering: Any
    confirm_signer: Any
    authz: Any
    keys: Any
    inference: Any
    call_cache: Any
    notify: dict[str, Any]
    queue: Any
    fts: Any
    graph_store: Any
    vector_store: Any
    lock_store: Any
    object_store: Any
    flows: dict[str, Any]
    console_metrics: Any
    otel_exporter: Any = None
    temporary_data: Any = None
    protocol: dict[str, Any] = field(default_factory=dict)  # 兼容读取面（R2 退役声明，见 facade）
    worker: Any = None
    accounts: Any = None
    jobs: Any = None
    opportunities: Any = None
    followups: Any = None
    read_policies: Any = None  # PolicyRegistry（ADR-008；包安装期注册产品分支）
    packs: dict[str, PackInstance] = field(default_factory=dict)
    event_handlers: dict[str, list[str]] = field(default_factory=dict)  # ADR-009：事件名→六段步骤名

    # ---- 映射垫片：既有 composition["x"] 调用方在迁移期继续工作 ----

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key) from None

    def __setitem__(self, key: str, value: Any) -> None:
        setattr(self, key, value)

    def __contains__(self, key: object) -> bool:
        return hasattr(self, str(key))

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def setdefault(self, key: str, default: Any) -> Any:
        if not hasattr(self, key):
            setattr(self, key, default)
        return getattr(self, key)

    # ---- 能力面（包间同步查询的唯一合法通道，ADR-007/009）----

    def capability(self, capability_id: str) -> Any:
        for instance in self.packs.values():
            if capability_id in instance.spec.provides and capability_id in instance.services:
                return instance.services[capability_id]
        raise KeyError(f"capability 未注册: {capability_id}")

    def publish_event(self, event_name: str, input: dict, context, tenant, metrics=None) -> None:
        """领域事件同步分发（ADR-009 最小实装，chg-011 R3）：订阅步骤在同事务内执行。

        任一订阅步骤失败（返回 False）→ 抛 RejectedTransaction 语义的 ValueError，
        发布方事务整体回滚（fail-closed：边与成员状态原子一致）。
        """
        from metamemory_framework.container.types import Evolution

        for step in self.event_handlers.get(event_name, ()):
            method = self.registry.lookup(step)
            if method is None:
                raise KeyError(f"事件步骤未注册: {step}")
            metrics_used = metrics if metrics is not None else self.console_metrics
            ok = method(input, {}, context, tenant, metrics_used, Evolution())
            if not ok:
                raise ValueError(f"事件订阅步骤失败: {step}")


def install_order(specs: list[PackSpec]) -> list[PackSpec]:
    """按 requires→provides 拓扑排序；声明序为稳定次序；环/缺供给显式报错。"""
    check_requirements(specs)
    ordered: list[PackSpec] = []
    installed: set[str] = set()
    pending = list(specs)
    while pending:
        progressed = False
        for spec in list(pending):
            if all(dep in installed for dep in spec.requires):
                ordered.append(spec)
                installed.update(spec.provides)
                pending.remove(spec)
                progressed = True
        if not progressed:
            raise ValueError(f"包依赖成环: {[s.name for s in pending]}")
    return ordered


def install_packs(kernel: Kernel, specs: list[PackSpec]) -> None:
    """拓扑序逐包安装：import 包模块 → 建 PackInstance → install(kernel, instance) → 事件订阅登记。"""
    for spec in install_order(specs):
        module = importlib.import_module(f"metamemory.capabilities.{spec.name}")
        instance = PackInstance(spec=spec)
        kernel.packs[spec.name] = instance
        module.install(kernel, instance)
        for event, step in spec.events_subscribe or ():
            kernel.event_handlers.setdefault(event, []).append(step)
