# ADR-009 领域事件总线（_03_tech_stack）

> 状态：accepted　日期：2026-11-17（组合式分层重设计裁定；包间反应的唯一合法机制）

## 背景

包间反应目前有三种事实形态，全部不合格：① 表读耦合——`layers._opportunity_view` 直查 `opportunity_listings`、`social_intents` 直查 `intent_details`；② 隐式级联——profile 源失效靠 `profile_sources` revision 在读时判断；③ 无挂点——画像发布、意图到期、硬遗忘等时刻没有任何通知面（现有 notify 三路只承载任务/节点生命周期事件，`executor._emit` 是唯一生产者）。能力包架构（ADR-007）要求包间禁止 import 内部模块，必须给跨包反应一个一等机制。

## 决策

1. **EventBus**：框架层 notify 扩展类型化领域事件通道——`outbox_events` 增加 `event` 通道，载荷 `{event, tenant_id, domain_id, pack, payload, occurred_at}`；`kernel.events.publish(name, payload)` 与业务写入**同事务**（复用现有 outbox 的同事务落库 + after_commit 语义）；
2. **订阅分发**：包在 PackSpec `events_subscribe` 中声明 `事件名 → 六段签名步骤`；worker drain 分发（至少一次，失败退避重试，超限转 pipeline_review_queue 带原因码——abstain 纪律同规）；
3. **首批事件名录**（v1）：`profile.published / profile.disabled`（layering 包发布）、`relationship.accepted / relationship.ended`（social 包）、`intent.expired`（intent 包，替代 maintenance 直调的过期扫描通知面）、`memory.hard_forgotten`（基底治理，供下游失效通知）、`opportunity.listing_changed`（opportunity 包）；
4. **表读禁令**：包禁止直读他包表；读他包状态=调 capability handle（同步查询面）或订阅事件（反应面）。现存两处表读耦合在 R4 改造：`layers._opportunity_view` → opportunity 包 capability handle；`social_intents` 对 intent_details 的聚合读 → intent 包 handle。

## 理由

- 事务性 outbox 是本仓已验收的可靠性原语（同事务落库、至少一次投递），扩展通道零新概念；
- 事件让"发布者不感知消费者"成立——商机、简报、情报台等未来产品都是事件订阅者，这是"组合实现功能"的反应面；
- 治理事件（硬遗忘/撤回）下游级联通知本来就是 _01 需求 §6 的显式场景（"源头失效+已知下游通知"）。

## 备选方案

| 方案 | 未选原因 |
|---|---|
| 进程内同步事件总线（无 outbox） | 丢失崩溃可靠性；分发失败静默违反 abstain 纪律 |
| 直接复用 webhook 出站 | webhook 是对外投递面（HMAC/退避/dead），不是内部包间反应面 |
| 每包轮询他包表 | 回到表读耦合；无时效保证 |

## 后果

- 正面：包间解耦有了两个合法通道（handle=同步查询、事件=异步反应）；跨包动作全部可审计（事件即审计线索）；
- 负面/代价：事件载荷必须自足（消费者不得反查发布者内部表），设计纪律成本；至少一次语义要求订阅步骤幂等；
- 度量：事件积压与失败率纳入观测（复用 metering 维度）。
