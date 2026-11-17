# 03 动作注册表与包清单 schema（_06_interface_design）

> 状态：confirmed　日期：2026-11-17（ADR-007/008/009 接口面）
> 单一事实源：REST 动作分派、MCP 工具、console 代理白名单、路由组全部由内核 ActionTable 与包 pages 生成；本文是 schema 定义与名录。

## 1. PackSpec（包清单，框架层 `metamemory_framework/pack.py`）

```python
@dataclass(frozen=True)
class PackSpec:
    name: str                      # "opportunity"
    version: int
    provides: tuple[str, ...]      # capability id，如 "opportunity.discovery"
    requires: tuple[str, ...]      # 依赖的其他包 capability id
    schemas: tuple[str, ...]       # 自有 DDL 文件名（schemas/ 下，sqlite+postgres 成对）
    actions: tuple[ActionSpec, ...]
    read_policies: tuple[ReadPolicy, ...]   # ADR-008 策略实例
    scopes: Mapping[str, tuple[str, ...]]   # scope 名 → 策略名组合（扩展 contacts 等）
    flows: tuple[str, ...]         # 自有流程 JSON 资源名
    schedules: tuple[ScheduleSpec, ...]     # {name, pipeline, interval_minutes}
    events_publish: tuple[str, ...]
    events_subscribe: Mapping[str, str]     # 事件名 → 六段步骤名
    config: type[ConfigSection] | None      # 包私有配置节
    pages: tuple[PageSpec, ...]             # console 页/代理路由声明
```

安装器（bootstrap）：按 requires 拓扑序 install → 装 DDL → 注册策略/scope → 注册动作 → 装流程 → 登记调度 → 订阅事件 → 校验。capability id 重复、require 无供给、动词重复 → 启动期 ValueError（组合错误不静默）。

## 2. ActionSpec（动作声明）

```python
@dataclass(frozen=True)
class ActionSpec:
    verb: str                # 对外动作名，与现网 REST/MCP 完全一致（兼容承诺）
    handler: str             # StepRegistry 步骤名（六段签名；service 归一后全部入表）
    roles: frozenset[str]    # 允许凭证角色 {"admin"} / {"admin","agent"} / {"admin","agent","reader"}
    human_only: bool         # True → agent/browser 凭证拒绝（AUTH-4030）
    owner_guard: bool        # True → 按 payload 引用校验 owner 归属
    ceiling_guard: bool      # True → visibility ceiling 校验（manage_*)
    rest: tuple[RestRoute, ...]   # (method, path 模板, 参数映射)；空=仅 /v1/protocol 泛用入口
    tool: ToolSpec | None    # MCP 工具投影（name/description/inputSchema/annotations）
```

分派语义（`call_protocol` 重写后）：

```text
action = ActionTable[verb]                     # KeyError → VALID-4004 未知动作
roles ∉ action.roles                            → AUTH-4030
action.human_only 且凭证非 human admin          → AUTH-4030
action.owner_guard → store 归属校验失败          → AUTH-4030
action.ceiling_guard → ceiling 校验失败          → AUTH-4030
method = REGISTRY.lookup(action.handler)        → 六段执行
```

浏览器凭证强制 `processing.mode=nlp`、agent 意图强制 `origin=agent_candidate`、add 注入 owner actor 三条通用语义保留在壳的分派前置段（非动作特判）。

## 3. 动作名录（v1，21 协议动词 + 3 归一新增）

| 动词 | 包 | roles | human_only | 守卫 | handler（步骤名） |
|---|---|---|---|---|---|
| add | 基底 | admin,agent | | | protocol.add |
| search | 基底 | admin,agent,reader | | | protocol.search |
| manage_correct / manage_visibility / manage_authz / manage_forget | 基底 | admin | ✔ | owner+ceiling | manage.correct / visibility / authz / forget |
| intent_declare | intent | admin,agent | | | intent.declare |
| intent_confirm / intent_update | intent | admin | ✔ | owner | intent.confirm / intent.update |
| social_invite / social_respond / social_share / social_withdraw | social | admin | ✔ | | social.* |
| social_list / social_intents | social | admin,agent | | | social.list / social.intents |
| layer_list | layering | admin,agent | | | layer.list |
| layer_classify / layer_sensitive_grant / layer_sensitive_revoke / layer_profile_create / layer_profile_set | layering | admin | ✔ | | layer.* |
| opportunity_settings / opportunity_configure / opportunity_discover / opportunity_detail | opportunity | admin,agent | | | opportunity.*（R4 归一） |
| followup_get / followup_list / followup_update | followup | admin,agent | | | followup.*（R4 归一） |

reader 角色可见面 = search/context/memory 读取（既有 _ROLE_DENIED 语义由 roles 字段数据化表达）。

## 4. 领域事件名录（v1，ADR-009）

| 事件 | 发布包 | 载荷要点 | 已接订阅 |
|---|---|---|---|
| profile.published / profile.disabled | layering | profile_id, revision, audience | opportunity：listing 可用性重判 |
| relationship.accepted / relationship.ended | social | 关系 id、双方 (tenant,domain,actor) | social 内部：撤回级联 revoke |
| intent.expired | intent | intent_id | 发现位回收（既有 sweep 保留，事件为通知面） |
| memory.hard_forgotten | 基底治理 | memory_id, tenant | layering：源失效标记；下游失效通知 |
| opportunity.listing_changed | opportunity | profile_id, state, expires_at | followup：墓碑复核提示 |
| credential.created / credential.revoked | identity | credential_id, kind | —（预留） |

载荷纪律：自足（消费者禁反查发布者内部表）；发布同事务（outbox event 通道）；订阅步骤至少一次、幂等、失败退避、超限入 pipeline_review_queue。

## 5. capability handle 名录（同步查询面）

| capability id | 提供包 | 暴露方法 |
|---|---|---|
| `identity.credentials` | identity | 凭证元信息查询（包内已用） |
| `layers.profiles.published` | layering | 画像当前发布态/受众判定 |
| `social.relationships` | social | 关系状态查询 |
| `intents.lifecycle` | intent | 意图状态/配额判定聚合读 |
| `opportunity.discovery` | opportunity | listing 当前态查询（layers._opportunity_view 改造点）、发现执行 |
| `opportunity.followups` | followup | 跟进状态查询 |

handle 是包 `__init__.py` 导出的 Protocol 类型实例；消费方 `kernel.capability(id)` 获取，缺依赖启动期报错。
