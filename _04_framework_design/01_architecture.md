# 01 架构与模块职责（_04_framework_design）

> 当前实现（2026-11-17，chg-010）：分层按 ADR-007 组合式能力包架构重切——四层单向依赖 shells → packs → substrate → framework。production 为 PostgreSQL/pgvector + 独立 API/Worker；lite 为 SQLite/FTS5。历史拓展项（Redis/MinIO/RLS）不代表全部装配；实际能力边界以 README.md / PRODUCTION.md 为准。

> 状态：confirmed　重写：2026-11-17（ADR-007/008/009）
> 来源：ADR-007（组合式能力包）、ADR-008（读策略 SPI）、ADR-009（领域事件）、`business/框架层_开源/1_框架设计.md`（A1-A15 继承有效）、`business/02_产品设计.md`（ADR 14/15/16 继承有效）。

## 1. 四层架构图

```mermaid
graph TB
    subgraph shells[应用壳 shells · 从注册表生成 · 零业务分支]
        S1[api：REST 路由组 + call_protocol 查表分派<br>SSE/Webhook/OAuth]
        S2[MCP Server：工具从 ActionTable 生成]
        S3[console：代理白名单+页面从包 manifest 生成]
        S4[client：stdio 桥/HTTP/采集队列]
    end
    subgraph packs[能力包 packs · metamemory/packs · manifest 组合]
        P1[layering<br>三层记忆/画像/敏感授权]
        P2[social<br>联系人关系]
        P3[intent<br>意图状态机]
        P4[opportunity<br>供需发现]
        P5[followup<br>线索跟进]
        P6[identity<br>自助账号/会话/OAuth]
    end
    subgraph substrate[记忆基底 substrate · metamemory 协议本体]
        C1[protocol：add/search 门面<br>VisionArbiter·读策略 SPI·授权三元组<br>审计/计量/事件/任务收据/血缘治理]
        C2[domain：双时态原子/原文情境/八类边<br>ReadScope=策略组合]
        C3[ingest：快通道/切分/门禁/查重/提取/锚定/校验/四态/建网]
        C4[query：五路召回/RRF/预算组装]
    end
    subgraph framework[框架内核 framework · metamemory_framework · 零业务]
        F1[pack 机制：PackSpec/安装器/ActionTable]
        F2[engine 图执行 + container 六段签名 + contract]
        F3[stores 9 槽位 + 部署档位]
        F4[queue 租约/检查点 + notify 三路+事件通道 + observe]
        F5[security：keys/DEK/账号原语]
    end
    S1 --> C1
    S2 --> C1
    S3 -->|只经 REST| S1
    S4 --> S1
    P1 --> C1
    P2 --> C1
    P3 --> C1
    P4 --> C1
    P5 --> C1
    P6 --> C1
    C1 --> C2
    C1 --> C3
    C1 --> C4
    C2 --> F2
    C3 --> F2
    C4 --> F2
    C1 --> F1
    F2 --> F3
    F2 --> F4
    C2 --> F5
```

依赖规则（audit_project.py 强制）：单向自上而下；**packs 之间禁 import 内部模块**——跨包只允许 capability handle（同步查询）或领域事件（异步反应，ADR-009）；domain/ingest/query 禁 import packs 与 protocol 产品模块（ADR-008 断倒置）；api 禁 import packs 内部（只经 ActionTable）。

## 2. 装配时视图（bootstrap）

```mermaid
sequenceDiagram
    participant B as bootstrap 组合根
    participant K as Kernel
    participant PK as 能力包（拓扑序）
    participant SH as 应用壳
    B->>K: 装配基底服务（db/store/engine/registry/notify/events/authz/audit/metering/keys/stores）
    loop 按 PackSpec.requires 拓扑序
        B->>PK: install(pack, kernel)
        PK->>PK: 装载自有 schema DDL
        PK->>K: 注册 ReadPolicy + scope 扩展
        PK->>K: 注册 ActionSpec（verb→六段步骤）
        PK->>K: 装载 flows + 登记 schedules
        PK->>K: 订阅领域事件
        PK->>PK: 构造包私有服务（如 OpportunityService）
    end
    K->>K: ActionTable 定稿（冲突动词启动即拒绝）
    B->>SH: create_app(kernel) / console(kernel) / client(kernel)
    SH->>SH: 路由/工具/白名单全部从 ActionTable 与 pages 生成
```

组合根纪律：`Kernel` 是类型化 dataclass（不再是 dict-DI）；`build_context` 属基底（api 不再持有依赖装配）；包私有服务只经 `kernel.capability("<capability-id>")` 跨包暴露。

## 3. 请求时视图（写与读）

写入：`POST /v1/memories` → ActionTable 查 verb=add（角色/human/owner/ceiling 守卫按 ActionSpec 数据执行）→ `protocol_add`：计量→幂等→快通道原文落袋→同事务入队 ingest 流程→202+SSE。

读取：`POST /v1/search` → verb=search → `protocol_search`：五路召回（ReadScope 谓词=scope 注册表策略组合，LIMIT 前收敛）→ RRF → 精排 → arbiter 三级裁决（输入预筛同源策略注册表）→ 预算组装（溯源引用）→ 命中写再巩固窗。

跨包反应：包发布领域事件（同事务 outbox）→ worker drain → 订阅包的六段步骤（至少一次、退避、超限入复核）。

## 4. 层职责表

| 层 | 模块 | 职责 | 对外暴露（见 _06） |
|---|---|---|---|
| framework | pack.py（新） | PackSpec/ActionSpec 数据类、安装器、ActionTable | PackSpec、install() |
| framework | container/engine/contract | 六段签名容器、图执行五关、契约映射 | 不变 |
| framework | stores/queue/notify/security/observe | 9 槽位、租约检查点、三路通知+事件通道、keys/DEK、观测 | 不变（notify 增 event 通道） |
| substrate | protocol.facade | add/search 门面（import 白名单唯一入口） | protocol.add/search |
| substrate | protocol.arbiter | VisionArbiter 三级裁决（粗筛/精裁/目的闸） | arbiter.decide |
| substrate | protocol.read_policy | ReadPolicy SPI + PolicyRegistry + scope 注册表（ADR-008） | ReadPolicy、register_policy |
| substrate | protocol.events | 领域事件发布面（同事务 outbox，ADR-009） | events.publish |
| substrate | protocol.authorization/audit/metering/jobs/governance | 授权三元组/审计链/计量账本/任务收据/manage 四子动词 | 不变 |
| substrate | domain/ingest/query | 领域模型与读写管道（domain 零产品 import） | 不变 |
| packs | packs.layering 等 | 产品能力：manifest + 六段动作 + 读策略 + 事件订阅 + console 页 | PackSpec 实例 |
| shells | api/console/client/mcp | 从 ActionTable/pages 生成的传输面 | REST/MCP/SSE |

框架职责封闭集合（A13 九项 + 安全基线）与负空间不变；新增第 11 项：**能力包安装与动作表**（注册组件容器职责的组合化表达）。

## 5. 公共机制

| 机制 | 方案 | 说明 |
|---|---|---|
| 配置 | dataclass schema + JSON + 环境变量；基底 section 严格白名单，pack section 由包自校验 | 未知基底项拒绝启动；包项由包 ConfigSection 校验（ADR-007 §机制 6） |
| 日志/追踪 | Metrics 门面 + OTel（task_id 根 span，六段签名自动埋点；API 进程周期 flush；traceparent 接续） | 业务零打点不变 |
| 异常 | 错误类型×处置策略表 + Undecidable→abstain | 不变（ADR-003） |
| 事务 | 入队与业务写入同事务；节点完成=原子提交；事件发布同事务（outbox） | PG SKIP LOCKED / lite CAS |
| 密钥 | DEK/KEK 两层 + 轮转 | 不变 |
| 审计 | append-only 月分区 + prev_hash 链；裁决放行/事件发布/订阅处置全量落审计 | 全量不采样 |
| Cell 路由 | 租户目录（tenant_id→cell_id）+ `421 MISDIRECTED` 路由强制 | ADR-012；single 模式恒等零开销 |
| 运维数据面 | cell_metrics/cell_status 聚合表 + `/v1/ops/*`（operator 门）+ console `/ops` 页 | chg-014；队列深度读 DB 非内存 |

## 6. 规模视图（ADR-012/013，chg-014）

十亿级目标（10 亿用户/300 万组织/100PB/100 万 QPS）的单元化形态：**分片键=tenant_id，cell=自治单元**（2000 cell × 50 万租户基线，参数化）。全局面（身份密钥/租户目录/组织注册表/发现索引/计量汇总/审计根验证）与 cell 局部面（episodes/entries/edges/tasks/audit 链体）拆分裁定、双写副本机制与 100PB 存储分层（原文内容寻址块出 PG 入对象槽）见 ADR-012/ADR-013；容量推导见 `business/06_规模与容量模型.md`。当前实现为**规模骨架**：租户目录+路由强制、对象化开关（默认 off）、运维数据面与监控页、分区基座；Redis/MinIO/S3/网关目录路由为接口就绪、适配器待接（ADR-004 缺失降级纪律）。
