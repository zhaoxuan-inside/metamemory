"""动作注册表声明（_06/03，ADR-007）：协议动词面与 MCP 工具投影的单一事实源。

基底动词在此数据化登记；能力包动作（layer_*/social_*/intent_* 等当前实现位置）
随 R4 物理归位后迁移进各自 PackSpec。handler 全部是 StepRegistry 六段步骤
（import 即注册）；roles/human_only/守卫由 call_protocol 按数据执行。
"""

from __future__ import annotations

from typing import TypedDict

# import 即注册：动作 handler 必须先进入 StepRegistry（bootstrap 同时依赖本模块副作用）
from metamemory.memory.protocol import (  # noqa: F401
    facade,
    governance,
    intents,
    layers,
    social,
)
from metamemory_framework.pack import ActionSpec, PackSpec, build_action_table

_ALL = frozenset({"admin", "agent", "reader"})
_WRITE = frozenset({"admin", "agent"})
_ADMIN = frozenset({"admin"})
_ADMIN_HUMAN = "Only a human-controlled admin credential may change contacts or sharing"
_LAYER_HUMAN = "Only the authenticated human owner may change memory layers or permissions"
_OWNER_HUMAN = "Only the human owner may govern this memory"

SUBSTRATE_SPEC = PackSpec(
    name="substrate",
    version=1,
    provides=("memory.protocol",),
    actions=(
        ActionSpec("add", "protocol.add", roles=_WRITE),
        ActionSpec("search", "protocol.search", roles=_ALL),
        # manage 四子动词：写侧治理（ADR 14）——human owner + 可见性上限
        ActionSpec(
            "manage_correct",
            "manage.correct",
            roles=_ADMIN,
            human_only=True,
            owner_guard=True,
            ceiling_guard=True,
            guard_message=_OWNER_HUMAN,
        ),
        ActionSpec(
            "manage_visibility",
            "manage.visibility",
            roles=_ADMIN,
            human_only=True,
            owner_guard=True,
            ceiling_guard=True,
            guard_message=_OWNER_HUMAN,
        ),
        ActionSpec(
            "manage_authz",
            "manage.authz",
            roles=_ADMIN,
            human_only=True,
            owner_guard=True,
            ceiling_guard=True,
            guard_message=_OWNER_HUMAN,
        ),
        ActionSpec(
            "manage_forget",
            "manage.forget",
            roles=_ADMIN,
            human_only=True,
            owner_guard=True,
            ceiling_guard=True,
            guard_message=_OWNER_HUMAN,
        ),
        # 意图（intent 包，R4 归位）：Agent 只产候选（prelude 强制 origin）
        ActionSpec("intent_declare", "intent.declare", roles=_WRITE),
        ActionSpec(
            "intent_confirm",
            "intent.confirm",
            roles=_ADMIN,
            human_only=True,
            owner_guard=True,
            guard_message=_OWNER_HUMAN,
        ),
        ActionSpec(
            "intent_update",
            "intent.update",
            roles=_ADMIN,
            human_only=True,
            owner_guard=True,
            guard_message=_OWNER_HUMAN,
        ),
        # 联系人（social 包，R4 归位）：变更类 human admin
        ActionSpec("social_invite", "social.invite", roles=_ALL, human_only=True, guard_message=_ADMIN_HUMAN),
        ActionSpec("social_list", "social.list", roles=_ALL),
        ActionSpec("social_respond", "social.respond", roles=_ALL, human_only=True, guard_message=_ADMIN_HUMAN),
        ActionSpec("social_share", "social.share", roles=_ALL, human_only=True, guard_message=_ADMIN_HUMAN),
        ActionSpec("social_withdraw", "social.withdraw", roles=_ALL, human_only=True, guard_message=_ADMIN_HUMAN),
        ActionSpec("social_intents", "social.intents", roles=_ALL),
        # 三层记忆（layering 包，R4 归位）：变更类 human admin，且可经 /v1/protocol 入口
        ActionSpec(
            "layer_list",
            "layer.list",
            roles=_ALL,
            protocol_entry=True,
        ),
        ActionSpec(
            "layer_profile_create",
            "layer.profile_create",
            roles=_ALL,
            human_only=True,
            protocol_entry=True,
            guard_message=_LAYER_HUMAN,
        ),
        ActionSpec(
            "layer_profile_set",
            "layer.profile_set",
            roles=_ALL,
            human_only=True,
            protocol_entry=True,
            guard_message=_LAYER_HUMAN,
        ),
        ActionSpec(
            "layer_classify",
            "layer.classify",
            roles=_ALL,
            human_only=True,
            protocol_entry=True,
            guard_message=_LAYER_HUMAN,
        ),
        ActionSpec(
            "layer_sensitive_grant",
            "layer.sensitive_grant",
            roles=_ALL,
            human_only=True,
            protocol_entry=True,
            guard_message=_LAYER_HUMAN,
        ),
        ActionSpec(
            "layer_sensitive_revoke",
            "layer.sensitive_revoke",
            roles=_ALL,
            human_only=True,
            protocol_entry=True,
            guard_message=_LAYER_HUMAN,
        ),
    ),
)


def build_table() -> dict[str, ActionSpec]:
    """当前装配的动作表（ADR-007 R4 形态）：基底 spec + 各包 spec 的动作合并。

    包动作自 chg-011 起以 PackSpec.actions 声明；重复动词启动即报错（不静默覆盖）。
    惰性导入 PACKS 断开 actions→packs→actions 环。
    """
    from metamemory.capabilities import PACKS

    return build_action_table([SUBSTRATE_SPEC, *PACKS])


# MCP 工具投影（_06/03 §2 tool 字段的非动词面补充）：schema 单源在此，
# 客户端 stdio 桥保留镜像并由 test_mcp_sdk 奇偶校验锁定。
class ToolSpec(TypedDict):
    name: str
    verb: str  # 对应协议动词；""=非动词投影（memory.status 任务查询）
    description: str
    properties: dict[str, dict[str, object]]
    required: tuple[str, ...]
    read_only: bool
    roles: tuple[str, ...]


TOOL_ADD: ToolSpec = {
    "name": "memory.add",
    "verb": "add",
    "description": "保存有真实来源和发生时间的记忆，返回异步任务；用 memory.status 查看整理状态。",
    "properties": {
        "source_uri": {"type": "string", "minLength": 1},
        "content": {"type": "string", "minLength": 1},
        "occurred_at": {"type": "string", "format": "date-time"},
        "actor": {"type": "string"},
        "topics": {"type": "array", "items": {"type": "string"}},
    },
    "required": ("source_uri", "content", "occurred_at"),
    "read_only": False,
    "roles": ("agent", "admin"),
}
TOOL_SEARCH: ToolSpec = {
    "name": "memory.search",
    "verb": "search",
    "description": "按当前身份与目的检索记忆，返回引文、处理方式与来源。",
    "properties": {
        "query": {"type": "string", "minLength": 1},
        "top_k": {"type": "integer", "minimum": 1, "maximum": 50},
        "purpose": {"type": "string"},
        "intent": {"type": "string", "enum": ["fact", "timepoint", "autobiographical"]},
        "scope": {"type": "string", "enum": ["self", "network", "public"]},
        "mode": {"type": "string", "enum": ["fused", "grep"]},
        "verify": {"type": "boolean"},
    },
    "required": ("query",),
    "read_only": True,
    "roles": ("admin", "agent", "reader"),
}
TOOL_CONTEXT: ToolSpec = {
    "name": "memory.context",
    "verb": "search",
    "description": "在 token 预算内组装当前任务所需记忆，保留出处和验证状态。",
    "properties": {
        "query": {"type": "string", "minLength": 1},
        "purpose": {"type": "string"},
        "token_budget": {"type": "integer", "minimum": 1, "maximum": 65536},
    },
    "required": ("query",),
    "read_only": True,
    "roles": ("admin", "agent", "reader"),
}
TOOL_STATUS: ToolSpec = {
    "name": "memory.status",
    "verb": "",
    "description": "查询本身份的数据域内的记忆整理任务，区分受理、成功与失败。",
    "properties": {"task_id": {"type": "string", "minLength": 1}},
    "required": ("task_id",),
    "read_only": True,
    "roles": ("admin", "agent", "reader"),
}
TOOL_MANAGE: ToolSpec = {
    "name": "memory.manage",
    "verb": "manage",
    "description": "管理员治理：纠错、视野、授权、遗忘。升档需完成确认。",
    "properties": {
        "action": {"type": "string", "enum": ["correct", "visibility", "authz", "forget"]},
        "payload": {"type": "object"},
    },
    "required": ("action", "payload"),
    "read_only": False,
    "roles": ("admin",),
}
TOOL_INTENT: ToolSpec = {
    "name": "intent.declare",
    "verb": "intent_declare",
    "description": "Agent 声明只产生候选，不会替用户确认意图。",
    "properties": {
        "content": {"type": "string", "minLength": 1},
        "visibility": {"type": "string"},
        "ttl_days": {"type": "integer", "minimum": 1},
        "expected_response": {"type": "string"},
    },
    "required": ("content",),
    "read_only": False,
    "roles": ("agent", "admin"),
}

#: MCP 工具面全集（memory.status 为任务查询投影，无协议动词）
MCP_TOOLS: tuple[ToolSpec, ...] = (
    TOOL_ADD,
    TOOL_SEARCH,
    TOOL_CONTEXT,
    TOOL_STATUS,
    TOOL_MANAGE,
    TOOL_INTENT,
)


def visible_mcp_tools(role: str) -> list[ToolSpec]:
    """按 key 角色过滤 MCP 工具（与 ActionSpec.roles 同一语义）。"""
    return [t for t in MCP_TOOLS if role in t["roles"]]
