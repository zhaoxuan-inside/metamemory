# ADR-012 Cell 单元化架构（_03_tech_stack）

> 状态：accepted　日期：2026-11-19（chg-014 十亿级重构裁定；服务目标：10 亿用户 / 300 万+组织 / 100PB / 100 万 QPS）

## 背景

现行 production 档是**单机全功能档**：PG 单库承载全部租户，`tasks` 表全局无分区（`queue/dispatch.py:139-148`），MetricsImpl 纯进程内存无聚合（`observe/metrics.py:32-118`），Object 槽仅本地 FS（`stores/sqlite_impl.py:544-566`），SSE 为 DB 轮询（`api/app.py:903-931`）。多进程能力已具备的事实面：租约任务日志（CAS/SKIP LOCKED）、kv_counters 心跳、持久 outbox、DB 限流——这些是多 cell 化的前提而非障碍。

方向正确且不动的骨架：ADR-004 九槽位抽象（槽位可替换）、ADR-007 能力包、ADR-008 读策略 SPI（谓词=cell 内 SQL）、租户级 DEK、RLS（chg-011 R4）。**重构策略=插槽不换核。**

## 决策

**分片键 = tenant_id。** 个人域 1:1 租户与组织租户天然适配：DEK 已按租户、全部业务表已含 tenant_id、RLS 谓词即租户谓词。

**Cell = 自治单元**：每 cell = PG 集群（1 主 2 副本）+ API 舰队 + Worker 舰队 + 缓存 + 本地任务日志。cell 独立 RPO/RTO，爆炸半径=单 cell。基线规模：2000 cell × 50 万租户（参数化：cell 数 = ceil(租户数/50 万)；容量推导见 `business/06_规模与容量模型.md`）。

**全局/局部服务拆分**（本 ADR 核心裁定）：

| 归属 | 服务 | 理由 |
|---|---|---|
| 全局 | 身份与密钥（api_keys 按 key_hash 分区 + 缓存层） | 认证先于路由；读多写少 |
| 全局 | 租户目录（tenant_id→cell_id） | 路由单点必须极薄（静态映射+DSN+缓存） |
| 全局 | 组织注册表（orgs.name_canonical 全局唯一语义） | 跨 cell 名称裁决 |
| 全局 | 发现索引（intent/机会/公开画像**仅元数据**） | 各 cell outbox 异步投影、可重建、无内容 |
| 全局 | 计量汇总 / 计费 | cell→全局流，只增不改 |
| 全局 | 审计根验证 | 各 cell 独立哈希链，全局只验链头（Merkle 森林） |
| Cell 局部 | episodes/entries/entities/edges/主题/patterns/tasks/audit 链体/sensitive_permissions | 读写皆密集，强一致性域=cell |

**读策略谓词必须 cell 内 SQL 可判**（ADR-008 不破坏）。跨 cell 关系数据的落地方式：
- `social_relationships` / `subject_edges`：**双写副本**——主行在全局（跨 cell 事实），副本（带 revision）进双方 cell 供策略谓词评估；副本过期 fail-closed；
- `org_members` 随组织所在 cell：成员经组织上下文路由到该 cell，天然单点，无需复制；
- 其余派生投影（公开画像/意图元数据）走 outbox→全局发现索引，单向可重建。

**路由**：gateway（按目录路由）→ cell API。`call_protocol`/`_access_context` 增路由强制：身份租户∉本 cell → `421 MISDIRECTED`（带目标 cell 提示头）；单 cell 模式恒等映射，行为零变化。

**写路径**：accept→cell API→fastpath 本地落袋（原文经对象化，ADR-013）→任务日志随 cell→Worker 消费；模型网关为全局共享池（按套餐 token 预算、批处理优先）。**读路径**：目录（缓存）→cell API→读策略（本地）→PG 副本+缓存→裁决器→溯源引用。

## 理由

- 租户分片使每条记忆（含锚点、边、授权）天然同 cell——溯源与血缘闭环不需要跨库事务；
- 全局面收敛到"路由元数据+无内容索引"，全局服务的数据量与 QPS 需求比内容面低三个数量级，单集群可承载；
- cell 独立故障域使 SLO 分级与灰度发布成为运维动作而非架构改造；
- 九槽位抽象使 Redis/对象存储/消息队列的接入是"插槽实现"而非核心重写。

## 备选方案

| 方案 | 未选原因 |
|---|---|
| 单库分区表（PG 原生 partition）直达 | 100PB/100 万 QPS 超出单 PG 集群工程上限（写入 WAL 与连接数天花板），分区表保留为 cell 内手段 |
| 按 user_id 哈希分片而非租户 | 打破租户=主权边界与 DEK 单位；同一租户数据散落使血缘/裁决跨库 |
| 微服务全面拆分（每域一服务） | 违反"核心层只做收发"裁定；cell 内单体+多副本的运维复杂度远低于分布式事务 |
| 全球多活先于 cell 化 | cell 是多活的前置单元；顺序不能倒置 |

## 后果

- 正面：容量线性扩展（cell 数即容量旋钮）；爆炸半径收敛；全局面薄到可多活；
- 负面/代价：跨 cell 关系读引入副本延迟窗口（fail-closed 兜底）；运维面新增目录与聚合层；
- 迁移路线（chg-014）：R1 文档 → R2 配置/目录/路由强制 + 原文对象化 + 派发修复 → R3 运维数据面 → R4 监控 Web → R5 部署与收口。真实分布式组件（Redis/MinIO/S3 适配器、跨 cell 复制总线、网关实现）= 接口与部署位就绪、实现按 ADR-004 缺失降级纪律后置，**单 cell 模式为当前唯一验收档**。
