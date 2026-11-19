# ADR-010 组织租户与成员身份模型（_03_tech_stack）

> 状态：accepted　日期：2026-11-19（chg-011 R1/R2；承接 A5"组织实例=组织租户"设计裁定与 _01 公理 1）

## 背景

组织表征整体缺位：`accounts.tenant_id UNIQUE` 使每租户 1:1 个人，"组织实例=组织租户"只是设计文本；`entities.entity_type` 从未赋值。US-5（组织 Admin 按角色/档位可见并可审计）无承载。

## 决策

**组织 = 多成员的租户**（公理 1"只有域一种主体"零扩展）：

1. `orgs(tenant_id PK, name_canonical UNIQUE 全局, verification_state, revision)`——组织是"多一行注册表记录的租户"；**不动 auth schema、不建 accounts 行**（`keys.identity_by_id` LEFT JOIN 容忍组织租户无 accounts 行）；
2. `org_members(role owner/admin/member × state pending/accepted/declined/left/removed × revision CAS)`；组织上下文经 `x-mm-org` 头：校验 accepted 成员后切换租户构造（身份仍为个人凭证，fail-closed）；agent 凭证暂不入组织上下文（委托另立）；
3. **不新增视野档位**——L3（域内）在组织上下文中天然获得组织语义；L1 仅作者、sensitive 仅作者（跨成员分享走既有逐条敏感授权），arbiter 零改动；
4. 组织域写入默认 visibility=L3（显式声明优先）；DEK 按组织租户自动铸造（TenantKeyStore 现行为）；
5. worker 任务组织身份：任务记录组织标记，worker 以个人轴比对+成员资格实时复检（被移除/退出→任务拒绝，fail-closed）；
6. 成员资格边（member_of）经 ADR-009 事件与成员状态**原子一致**（accept→active，leave/remove→revoked，订阅方失败=发布方事务回滚）；
7. 企业核验（R2）：`org_verifications` method=manual（本地人工档），operator 裁定，年度到期 sweep→unverified；verified 徽章入组织画像投影；公网自动认证不宣称。

## 理由

- 组织租户化让"组织表征"（共同记忆、组织画像、组织 Agent）与个人表征共享同一套收发协议与视野裁决——零新增主体类型；
- 免 accounts 行避免 auth schema 迁移与登录面混淆（组织不需要登录，成员以个人身份进入）；
- name_canonical 全局唯一使共同出现派生可做精确匹配（跨租户注册表=公开元数据）。

## 备选方案

| 方案 | 未选原因 |
|---|---|
| 组织=个人账户+成员标签 | 打破租户=主权边界；组织记忆与个人记忆混居无法隔离 DEK |
| 新增视野档位 L6 组织 | 裁决器改动波及全部读路径；L3 语义在组织域已成立 |
| 成员资格即内容权限 | 违反"关系永不蕴含权限"（social 切片纪律）——成员资格只决定组织域内档位可见性 |

## 后果

- 正面：US-5 落地；组织画像/共同记忆/组织 Agent（后续）全部复用既有机制；
- 负面/代价：组织上下文贯穿受理/worker/读策略三处（本次全部接线）；owner 移交、组织 Agent 凭证另立后账。
