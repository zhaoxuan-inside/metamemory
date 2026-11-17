# 03 能力包目录（_04_framework_design）

> 状态：confirmed　日期：2026-11-17（ADR-007 落地文档）
> 每包一张清单：provides/requires（capability id）、动作（对外动词名不变）、读策略与 scope、事件、schema 归属、console 页。基底保留面见 01_architecture.md §4。

## 1. 包索引

| 包 | 目录（R4 后） | provides | requires | 现代码来源 |
|---|---|---|---|---|
| layering | packs/layering/ | `layers.classify` `layers.sensitive_authz` `profiles.published` | `identity.credentials` | protocol/layers.py + access 层谓词 + layer schema |
| social | packs/social/ | `social.relationships` | `layers.profiles.published`（画像受众 contacts 判定） | protocol/social.py + social schema |
| intent | packs/intent/ | `intents.lifecycle` | —（intent_details 表随基底 schema 保留） | protocol/intents.py |
| opportunity | packs/opportunity/ | `opportunity.discovery` | `layers.profiles.published` | protocol/opportunities.py + opportunity schema |
| followup | packs/followup/ | `opportunity.followups` | `opportunity.discovery` | protocol/followups.py + followup schema |
| identity | packs/identity/ | `identity.credentials` `identity.browser_sessions` | —（keys/DEK 原语在框架层） | api/auth 路由 + oauth.py + framework/accounts 原语组装 |

## 2. 各包清单

### layering（三层记忆）

- **动作**：`layer_list` / `layer_classify` / `layer_sensitive_grant` / `layer_sensitive_revoke` / `layer_profile_create` / `layer_profile_set`（human admin，owner_guard）
- **读策略**（ADR-008）：`LayerPolicy`（agent 走 credential_owners 委派链 + sensitive_permissions 逐条授权；human 走 owner 持有）、`ProfilePolicy`（profile_state=published + audience + profile_sources 源失效级联）；scope 扩展：contacts 组合=owned+contact+profile-contacts
- **事件发布**：`profile.published` / `profile.disabled`；**事件订阅**：`memory.hard_forgotten`→源失效标记
- **schema**：credential_owners / episode_access / memory_access / sensitive_permissions / profile_sources（*_layer_tables.sql 归包）
- **console 页**：我的三层记忆 / 画像草稿与启用 / 敏感授权管理

### social（联系人）

- **动作**：`social_invite` / `social_list` / `social_respond` / `social_intents` / `social_share` / `social_withdraw`（变更类 human admin）
- **读策略**：`ContactPolicy`（accepted 关系双向匹配谓词）
- **事件发布**：`relationship.accepted` / `relationship.ended`；**事件订阅**：`relationship.ended`→撤回级联（authorization_records revoke）
- **schema**：social_relationships / social_authorizations
- **表读耦合修复**：`social_intents` 对 intent_details 的聚合读改为 intent 包 capability handle

### intent（意图）

- **动作**：`intent_declare`（agent 强制 origin=agent_candidate）/ `intent_confirm` / `intent_update`（human）
- **事件发布**：`intent.expired`（sweep 命中）；**订阅**：无
- **schema**：intent_details（随基底核心 schema 保留——意图是记忆类型，ADR 14）
- **能力句柄**：`intents.lifecycle`（供 social 包聚合查询、发现位配额判定）

### opportunity（供需发现）

- **动作**：`opportunity_settings` / `opportunity_configure` / `opportunity_discover` / `opportunity_detail`（R4 六段化注册，现直调类方法）
- **事件发布**：`opportunity.listing_changed`；**事件订阅**：`profile.published/disabled`→listing 可用性重判
- **schema**：opportunity_listings
- **能力句柄**：`opportunity.discovery`（供 followup 包、layers._opportunity_view 改造后使用）

### followup（线索跟进）

- **动作**：`followup_get` / `followup_list` / `followup_update`（本人私有，全角色禁用语义在包内）
- **事件订阅**：`opportunity.listing_changed`→墓碑复核提示（不自动改状态）
- **schema**：opportunity_followups
- **约束**：requires `opportunity.discovery`——复用其公开查询面，禁直读 opportunity_listings

### identity（自助账号）

- **动作**：REST 面 `auth.challenge/register/login/session/logout/password`（路由声明于包，非协议动词）；OAuth2-PKCE `/v1/oauth/*` 签发 agent key（ceiling=L2）
- **事件发布**：`credential.created / credential.revoked`
- **schema**：accounts / credential_types / browser_sessions / auth_challenges / auth_rate_buckets / auth_kdf_slots / platform_operators（*_auth_tables.sql 归包）；task_authorizations 随基底（任务收据原语）
- **依赖原语**：framework/security（ApiKeyStore/AccountAuth/DEK）——包只做产品流程组装

## 3. 基底保留面（不是包）

| 面件 | 理由 |
|---|---|
| add/search/context 门面 + ingest/query 管道 | ADR 14 收发协议本体 |
| manage 四子动词 + recompute/publish 流程 | 写侧治理=接收的逆操作 |
| VisionArbiter + ReadPolicy SPI | 公理 6 唯一裁决入口（策略归包、裁决器归基底） |
| authorization_records 授权三元组 + vision_rules | 跨包裁决谓词的数据源 |
| audit/metering/events/jobs | 不可拆横切 |
| tasks/queue/notify/keys/DEK/accounts 原语 | 框架层职责 |

## 4. 安装顺序（当前依赖图）

```
identity → layering → {social, opportunity} → followup
intent（独立，schema 在基底）
```

provides/requires 冲突（capability id 重复、require 无供给、动词重复注册）在 bootstrap 安装期显式拒绝——组合错误启动即失败，不静默。
