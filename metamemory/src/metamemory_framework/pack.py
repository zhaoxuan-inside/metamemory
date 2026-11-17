"""组合机制（ADR-007）：PackSpec/ActionSpec 数据契约与动作表构建。

包清单是"加功能=装包"的组合契约（_06/03）；动作表是 REST/MCP/console 的
单一事实源——重复动词在构建期显式拒绝（组合错误不静默）。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ActionSpec:
    """协议动作声明：动词 → 六段签名步骤 + 守卫与投影元数据。"""

    verb: str
    handler: str  # StepRegistry 步骤名（六段签名；service 归一后全部入表）
    roles: frozenset[str]  # 允许凭证角色（key 即查询者，AUTH-4030）
    human_only: bool = False  # True → 仅 human admin（Agent/网页变更类拒绝）
    owner_guard: bool = False  # True → 按 payload 引用校验对象归属（is_owner）
    ceiling_guard: bool = False  # True → 可见性上限校验（manage_*）
    protocol_entry: bool = False  # True → 可经 POST /v1/protocol 动作入口调用
    guard_message: str = ""  # human_only 拒绝时的对外文案（行为等价迁移）
    tool: dict[str, object] | None = None  # MCP 工具投影（name/description/properties/required/roles）


@dataclass(frozen=True)
class PackSpec:
    """能力包清单：安装器按 requires 拓扑序安装（schema→策略→动作→流程→调度→事件→页）。"""

    name: str
    version: int
    provides: tuple[str, ...] = ()  # capability id（供他包 capability() 获取）
    requires: tuple[str, ...] = ()  # 依赖的其他包 capability id
    schemas: tuple[str, ...] = ()  # 自有 DDL 文件名（schemas/ 下，sqlite+postgres 成对）
    actions: tuple[ActionSpec, ...] = ()
    flows: tuple[str, ...] = ()  # 自有流程 JSON 资源名
    schedules: tuple[dict[str, object], ...] = ()  # {name, pipeline, interval_minutes, ...}
    events_publish: tuple[str, ...] = ()  # ADR-009 领域事件
    events_subscribe: tuple[tuple[str, str], ...] = ()  # (事件名, 六段步骤名)
    pages: tuple[dict[str, object], ...] = ()  # console 页/代理路由声明


def build_action_table(specs) -> dict[str, ActionSpec]:
    """动词→ActionSpec；重复动词=组合错误，启动期 ValueError（禁静默覆盖）。"""
    table: dict[str, ActionSpec] = {}
    for spec in specs:
        for action in spec.actions:
            if action.verb in table:
                raise ValueError(f"动作重复注册: {action.verb}（{spec.name}）")
            table[action.verb] = action
    return table


def check_requirements(specs) -> None:
    """provides/requires 校验：require 无供给 = 组合错误，启动期拒绝。"""
    provided: set[str] = set()
    for spec in specs:
        provided.update(spec.provides)
    for spec in specs:
        missing = set(spec.requires) - provided
        if missing:
            raise ValueError(f"包 {spec.name} 缺少依赖能力: {sorted(missing)}")
