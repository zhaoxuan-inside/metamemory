# ADR-008 读策略 SPI 与裁决收敛（_03_tech_stack）

> 状态：accepted　日期：2026-11-17（组合式分层重设计裁定；消解 domain→protocol 倒置依赖）

## 背景

读路径的可读性裁决存在两套并行评估面：① SQL 谓词面——`ReadScope.predicate()` 在所有召回 LIMIT/排序之前收敛租户/授权/可见性（性能防线），其中三层记忆谓词 `layer_predicate`（`protocol/access.py:29-97`）是一段内嵌 `credential_owners/sensitive_permissions/social_relationships/profile_sources` 产品表 SQL 的硬编码；② VisionArbiter 裁决面——粗筛→精裁→目的闸（审计防线）。两处的问题：

- `domain/repository.py:111` 与 `domain/search.py:83` 在函数内反向 import `protocol.access`——**domain（基底）依赖 protocol 的产品知识**，分层倒置；
- 新增可见性域（如未来的组织协作面）必须改 `access.py` 单体函数；
- 两套评估面的谓词来源不一致（arbiter 不知道 sensitive/factual/profile，靠 `may_read` 预筛间接焊入）。

## 决策

1. **ReadPolicy SPI**（基底 `protocol/read_policy.py`）：`predicate(scope, alias, dialect) -> (sql, params)`，策略=数据，注册进 `PolicyRegistry`；
2. **基底只持有通用策略**：owner 活性（credential_live/owner_live）、可见性上限、发布目的闸、质量过滤（gray/stale/injected）——不含任何产品表；
3. **产品策略归包**：layering 包注册 `LayerPolicy`（sensitive/factual 谓词）与 `ProfilePolicy`（profile_state/audience/profile_sources 源失效级联）；social 包注册 `ContactPolicy`（accepted 关系可见性）；
4. **scope 注册表**：`self/contacts/network/public` = 策略组合表（基底定义默认组合，包可扩展新 scope）；`ReadScope.predicate()` 改为按 scope 拼接注册表策略——domain 零产品 import；
5. **裁决收敛**：VisionArbiter 唯一裁决入口不变（公理 6）；其输入预筛（`may_read/may_read_raw`）改走同一 PolicyRegistry——SQL 谓词面（集合过滤）与裁决面（逐条审计+目的闸）共用一个策略源，新增可见性域自动同时进入两套评估面；
6. SQL 方言：策略实现需同时给出 SQLite/PG 形态（现有 layer_predicate 本就是双库共用的 SQL 方言，迁移时参数化拆分）。

## 理由

- 倒置依赖是审计工具无法容忍的分层违规，且是新增产品可见性域的成本放大器；
- "策略即数据"与本仓既有裁定同构（异常策略引擎、json-logic 视野规则、切分演化参数）；
- 双评估面合并策略源后，"视野无特殊通道"在实现层获得单一事实点。

## 备选方案

| 方案 | 未选原因 |
|---|---|
| 把 layer_predicate 留在 access.py、只断 import（domain 经回调注入） | 产品知识仍住基底，只是把耦合藏进回调 |
| 废除 SQL 谓词面、全走 arbiter 逐条裁决 | 召回候选集在 LIMIT 前收敛是性能防线（PRODUCTION.md 已验收的"候选先发模型后鉴权"修复），不可退 |
| 读策略走 json-logic 全数据化 | SQL 谓词必须可索引（EXISTS/JOIN），json-logic 无法表达集合查询 |

## 后果

- 正面：domain 零 protocol import（审计规则可表达）；新增可见性域=包内新增一个策略类+scope 登记；arbiter 与 SQL 谓词永不漂移；
- 负面/代价：策略函数签名受 scope/dialect 约束，SQL 拼接的可读性下降；需要反证测试保证策略缺席时 fail-closed（无策略=无可读）。
