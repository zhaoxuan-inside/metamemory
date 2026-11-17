# ADR-007 组合式能力包架构（_03_tech_stack）

> 状态：accepted　日期：2026-11-17（组合式分层重设计裁定；部分取代 ADR-002 的"层=仓"叙述，闭源边界后移为包迁移动作）

## 背景

三层两仓（ADR-002）在实践中失效为"名义分层"：产品功能（三层记忆/社交/意图/商机/跟进）全部长在核心层 `metamemory/protocol/`，与 add/search 门面并列；`OpportunityService/FollowupService/JobAuthorization` 是普通类，绕过六段签名、StepRegistry、VisionArbiter 唯一裁决入口；`call_protocol` 21 动词白名单 + 前缀 importlib 分派在 REST/MCP/console/client 四处各有一份手工副本；组合根 composition dict 28 键顺序敏感拼接（followups 依赖 opportunities 先装）；bootstrap 反向 import `api.app.build_context`。加一个功能要同步改 4+ 处，"组合实现功能"无机制承载。

调研确认的耦合事实（2026-11-16 全量）：

1. `domain/repository.py:111` 在 `ReadScope.predicate()` 内反向 import `protocol.access.layer_predicate`（domain→protocol 倒置）；
2. `access.py:29-97` `layer_predicate` 巨型 SQL 内嵌 `social_relationships/sensitive_permissions/profile_sources` 三个产品域的表——通用读策略焊死产品 schema；
3. `layers._opportunity_view` 直查 `opportunity_listings`、`social_intents` 直查 `intent_details`——包间靠表读耦合；
4. `domain/persist.py:90-99` 通用仓储构造函数装载全部产品 DDL；
5. 契约文件运行时未接线、subflow 零用例、scheduler.jobs 空配置——框架已有的组合骨架空转。

## 决策

分层从"层=仓"改为"**层=包命名空间**"，四层单向依赖：`应用壳 shells → 能力包 packs → 记忆基底 substrate → 框架内核 framework`。

| 层 | 归属 | 职责 |
|---|---|---|
| 框架内核 framework | `metamemory_framework`（不动） | container/engine/stores/queue/notify/security/contract/observe + 新增 pack 机制（`pack.py`）与事件分发；零业务不变 |
| 记忆基底 substrate | `metamemory.{protocol,domain,ingest,query}`（瘦身） | 只含 ADR 14 收发协议本体：add/search/context/manage 门面、VisionArbiter、读策略 SPI、授权三元组、审计/计量/事件/任务收据、血缘治理 + domain/ingest/query |
| 能力包 packs | `metamemory/packs/<name>/`（新） | 产品能力：layering/social/intent/opportunity/followup/identity——每包一份 PackSpec manifest，自装载 schema、注册动作/读策略/流程/调度/事件订阅/console 页 |
| 应用壳 shells | api/console/client/mcp（瘦身） | 全部从内核注册表生成：REST 动作分派、MCP 工具、console 代理白名单均源自 ActionTable，零业务分支 |

组合契约 = **PackSpec**（框架层 dataclass）：`name/version/provides/requires/schemas/actions/read_policies/scopes/flows/schedules/events_publish/events_subscribe/config/pages`。bootstrap 按 `requires` 拓扑序安装：装载 DDL → 注册读策略 → 注册动作 → 装载流程 → 登记调度 → 订阅事件 → 校验。

**包间纪律（审计工具强制）**：packs 之间禁止 import 对方内部模块——只允许经 capability handle（`kernel.capability("<capability-id>")`，包在 provides 中声明）或领域事件（ADR-009）反应；domain/ingest/query/protocol 禁 import packs；api 禁 import packs 内部。

**闭源边界后移**：pack 目录是自足的（manifest+代码+schema+页面），将来业务闭源仓只需迁移 pack 目录到外部仓并以同一 PackSpec 机制接入——机制零改动。本仓 `packs/` 内的包当前全部随开源发布；哪个包迁出闭源是后续商业裁定，不再是架构约束。

## 理由

- "组合实现功能"的唯一可靠载体是声明式 manifest + 注册表，而不是约定（前缀命名分派已被证伪）；
- 包自足性让"加功能=装包"成立：不改内核、API、控制台、MCP、配置任何一处；
- 闭源边界从"仓库边界"降维为"目录边界"，开源承诺（关于自己的知晓可审计）与商业演进（网络资产闭源）不再互斥；
- 现有骨架（StepRegistry 多版本、六型节点流程、契约、调度槽位）是现成的包内容承载机制，本次接线而非重造。

## 备选方案

| 方案 | 未选原因 |
|---|---|
| 恢复严格三层两仓（产品包全部移出独立仓） | 现实是社交切片已在本仓交付且继续演进；先立机制后迁移，机制不变时迁移是纯目录动作 |
| 全部并入核心开源、放弃闭源叙事 | 商业模式（网络资产云端独占）仍需技术可迁移的边界 |
| 只加注册表不动物理布局 | "层"与"包"不一致会长期误导（protocol/ 里住产品模块），倒置依赖无法被审计规则表达 |

## 后果

- 正面：动词/工具/路由/页面四份副本收敛为 ActionTable 单源；测试按包隔离；新增产品能力不需要触碰基底与壳；
- 负面/代价：一次性物理迁移（R4）触碰全部测试 import；PackSpec 是新学习面；
- 迁移路线：R1 动作表 → R2 组合根类型化 → R3 读策略 SPI → R4 packs 归位 → R5 领域事件 → R6 配置分节收口（每阶段全量门禁绿后进下一阶段；对外 REST 动词名/MCP 工具名/HTTP 路径全部不变）。
