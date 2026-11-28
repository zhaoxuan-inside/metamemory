# 04 目标架构定稿 v1.1（重构正本）

> 状态：confirmed（重构期间唯一目标契约）
> 日期：2026-11-28
> 来源：架构评审对话（用户逐轮裁定）+ 70 条需求覆盖检验 + PRODUCTION.md 发版纪律 + vLLM Semantic Router 信号-决策架构
> 定位：**记忆管理垂直 Agent 平台**——记忆数据的接收、生产、查询由持久运行的智能体驱动。
> 重构方式：**绞杀式**（结构重写、行为保真）；版本定位 **0.0.1**（0.0.x=一切可变，门槛=全量门禁绿，重构不 bump 版本）。

## 0. 版本与重构纪律

1. 重构期间版本保持 0.0.1（正本 `metamemory/pyproject.toml`）；0.0.x 内 schema/动作面/内部结构均可破坏性变更。
2. 行为等价验收：迁移类改动（A 类）57 个测试文件必须原样全绿；替换类（B 类）用既有测试 + PRODUCTION 修复表逐条复验。
3. 一次只动一个子系统；迁移与替换禁止混入同一 PR；旧实现保留一个阶段（影子可切回），验收门过后才删。
4. 门禁不放松：ruff / mypy / audit import 方向 / 真实网关评测，重构期不豁免。
5. 事件正本切换带并行期：新旧双写对账一致后才切正本、删旧路径。

## 1. 设计原则

| # | 原则 | 含义 |
|---|---|---|
| P1 | 确定性事务用 workflow，判断性决策用 agent | 提取/切分/建网走固定管道；合并/遗忘/检索补取走 agent；agent 会话本身也是持久状态机 |
| P2 | 事件日志为正本，索引为投影 | 一切记忆变动先落事件流水；FTS/向量/图边都可删除重建 |
| P3 | fail-closed 安全收紧 | 安全类信号与门禁只能收紧置信度，任何下游不得放宽 |
| P4 | 无引文不记忆，无裁决不交付 | 条目必须锚定原文 span；任何出站必须过唯一裁决入口 |
| P5 | Owner 主权 + 真实评测 | 分层/画像/授权由 Owner 决定（**系统不代写画像内容、不默认暴露**，AI 只出提示）；评测只用真实标注集与真实网关 |

## 2. 决策记录

| 类别 | 内容 |
|---|---|
| **废止** | ADR-006 单端点无降级链 · prompt 内联代码 · 半自研 journal 检查点 · SQLite/PG 双实现（统一 PG 内核，本地档嵌入式 PG）· 索引即最终状态 · 六段签名仪式（改为类型化步骤协议 + contract/assertor 断言保留；既有代码迁移期不强制改，audit 规则随 M2 切换） |
| **保留** | 双时态原子/原文锚/八类边/ReadScope · 能力包拓扑 + 类型化动作注册表 · VisionArbiter 单点裁决 + 授权三元组 · 四态路由（extract/fold/keep_raw/abstain）· 客户端离线采集队列 · KEK→DEK 分层加密 · **画像用户整理 + 显式暴露开关**（产品主权，见 §5） |
| **新建** | Agent 运行时 · Durable Engine · 推理路由 · 提示词管理 · 沙箱 · 信号框架 · PII 管线 + 落盘脱敏（span 保位）· 四级评测 + E2E 层 · 多 Cell 基座 · 运维面 · Skill 安装 · 通知面整合 |

裁决落定（原 🔶 项）：
- **六段签名**：废止仪式，保留断言器；新代码用类型化步骤协议（显式 context/evolution 参数 + 断言器校验）。
- **机会发现查询无痕**：维持产品承诺（查询内容零留痕：不存记忆/任务/审计/模型调用/缓存），豁免面在安全章显式声明；出站闸不受豁免。
- **SQLite 承诺**：改为统一 PG 内核 + 嵌入式 PG 本地档；README / social-guide 同步修订（M2 内完成）。

## 3. 总体架构

```mermaid
graph TB
    USERS["使用者：用户 · 编码工具 · 外部系统"]
    subgraph L5["⑤ 接入层"]
        direction LR
        I1["MCP Server"]
        I2["REST API · SSE"]
        I3["客户端 SDK / 生命周期钩子 / 离线采集队列 / 可安装 Skill"]
        I4["Console · Webhook 入口"]
        I5["运维数据面 /v1/ops/*（operator 门槛）"]
    end
    subgraph L4["④ Agent 运行时"]
        direction LR
        A1["Agent Loop：plan→act→observe→decide<br/>会话 · 轨迹 · 步数/成本/时延预算"]
        A2["工具面：类型化注册表 · 副作用分级"]
        A3["人在环：审批 = durable signal"]
    end
    subgraph L3["③ 执行编排层 Durable Engine"]
        direction LR
        O1["事件溯源 Workflow Runtime<br/>history 落库 · 崩溃=重放 · 租约接管"]
        O2["Durable Timer / Signal / Saga"]
        O3["llm_calls 幂等缓存（key=prompt版本+模型+输入hash）"]
        O4["三大常驻流：接收 / 生产 / 查询"]
    end
    subgraph L2["② 记忆能力层"]
        direction LR
        C1["记忆基底：双时态原子 · 原文锚 · 八类边 · ReadScope"]
        C2["能力包：layering/social/intent/opportunity/followup/identity/org/network/document/entity/theme/trust"]
        C3["VisionArbiter + 授权三元组"]
    end
    subgraph L1["① 平台支撑层"]
        direction LR
        S0["信号框架：采集→加工→映射→动作链"]
        S1["推理路由：端点池 · 任务选模 · QoS · 熔断"]
        S2["提示词管理：版本 · 灰度 · lineage"]
        S3["沙箱：隔离执行 · 资源配额"]
        S4["安全：会话策略 · KEK→DEK · 出站闸"]
        S5["限流/请求体上限 · 审计 · 计量 · OTel · 通知三路"]
    end
    subgraph DP["数据层"]
        direction LR
        D1[("事件日志 = 唯一正本")]
        D2[("投影：原子表 / FTS / 向量(带模型版本 namespace) / 图边 / 发布摘要")]
        D3[("对象存储：原文密文 · 冷档")]
    end
    subgraph IP["推理面"]
        M1["vLLM 池 · 嵌入服务 · 云 API 兜底"]
    end
    subgraph QL["质量保障体系"]
        E1["评测五级 · 上线门禁 · 线上巡检"]
    end
    USERS --> L5 --> L4 --> L3 --> L2 --> L1
    L1 --> DP
    L1 --> IP
    QL -.-> L4
    QL -.-> L3
    QL -.-> L1
```

## 4. 信号框架（借 vLLM Semantic Router + 四差异）

四段：**采集**（keyword / embedding / 分类器 / 记忆域信号源，可插拔）→ **加工**（AND/OR 组合、优先级消解、缺省兜底、置信传播、信号留痕）→ **映射**（决策表=版本化资产 + 租户覆盖层：写侧路由 / 读侧裁决输入 / 推理选择）→ **动作链**（pii: redact/hash/mask · guard: 拦截/隔离复核 · prompt 绑定 · 缓存 · 计量打标）。

四个本质差异：
1. **决策持久**：信号值 + 配置版本随决策沉淀为记忆血缘，可回放评测；
2. **fail-closed 内建**：安全类信号只收紧不放宽，是框架约束不是配置自觉；
3. **脱敏落盘且 span 保位**：掩码原位替换保锚定坐标，原文仍加密保管；
4. **配置为租户级版本化资产**（`assets/signals/` + `assets/decisions/` + 租户扩展包），非平台 CRD。

## 5. 数据分层模型（用户裁定修正版）

**四级形态，三级归属（两级自动 + 两级用户），禁止自动升档，暴露永远是显式开关。**

| 级 | 内容 | 谁的动作 | 系统角色 |
|---|---|---|---|
| ① 原始数据 | 原文（episode，AES-256-GCM，append-only） | 管道自动接收 | 守门 + 留痕 |
| ② 记忆抽取 | 提取条目（锚定原文 span，四态路由） | 管道自动执行 | 默认最低视野 L1/L2，**永不自动升档** |
| ③ 公开画像 | **用户整理的画像（草稿态）** | **用户**：选来源（≤32）、写内容（≤8192）、存草稿 | 只做辅助：来源有效性追踪、脱敏检查**提示**（不代写）、stale 传播 |
| ④ 公开信息 | 发布摘要 / 机会列表 / 发现面 | **用户**：暴露开关 + 受众（public/contacts）+ 随时停用 | 执行开关、白名单出站、来源失效自动下线 |

正交轴：内容轴（sensitive/factual/profile，Owner 归类，敏感横切永不公开）× 视野轴（L1→L5 单调，凭证 ceiling 截断）× 置信轴（S1 原文精确对应 … S3 以下注入疑，不进发现面）。公开面检索只用发布摘要，原始向量不进语义路（防倒退条款 C13）。

## 6. 记忆能力层：四条功能线 + 两条支柱

- **接收**（进得来）：统一受理登记 → 切分（span 保底可逆）→ 信号门禁（PII/注入分类器）→ 查重（精确+近重复）→ 快通道上架。
- **生产**（变得准）：提取（nlp/模型双路，未配模型可用）→ 原文锚定 → NLI 校验 → 四态路由 → 关联建网。
- **查询**（找得到）：意图理解 → 五路投影召回 → 融合排序+精排 → Agent 组装（多跳/补取/预算）→ 裁决→带引用交付。
- **治理**（管得住）：更正/撤回 → 可见范围 → 授权三元组 + 敏感 TTL 授权 → 遗忘（与备份保留分离）。
- **支柱**：分层记忆与画像（用户整理 + 显式暴露，见 §5）· 关系与洞察（联系人/意图/供需/线索）。

## 7. 执行语义：三大常驻流

| 流 | 驱动 | Durable 语义 |
|---|---|---|
| 接收 | 工具/采集队列/webhook → 幂等入队 → 提取 workflow | 每步 history 落库；崩溃重放，已完成 LLM 步骤走缓存不重算 |
| 生产 | consolidate/publish/recompute 计划 + 领域事件反应 → Agent 维护决策 | 人工审批 = signal + timer（到期按默认策略）；跨包写侧 saga 补偿 |
| 查询 | search/context → 投影召回 → Agent 组装 → 裁决交付 | 在线 QoS（P0）；补取受时延预算约束；发现查询豁免面见 §2 |

## 8. 平台支撑层规格

| 子系统 | 规格 |
|---|---|
| 信号框架 | 信号源插件协议 + 决策表版本化资产 + 动作链；安全收紧规则内建；逐信号 precision/recall 套件 |
| 推理路由 | 实现 InferenceProvider 协议；端点池、任务类绑定（提取/NLI/嵌入/精排/agent）、在线 P0/离线 P1、熔断、token 成本入计量；显式声明 fallback，全路不可用=显式错误 |
| 提示词管理 | `assets/prompts/<task>/v<N>` 版本化；渲染记 lineage；灰度→稳定→弃用；结构化输出 schema 与版本绑定 |
| 沙箱 | SandboxProvider 槽位协议；容器隔离、默认无网络、egress 白名单、配额、执行审计 |
| 安全 | 会话策略（闲置 30min/上限 12h/HttpOnly/CSRF/Origin/改密级联含可选撤销 Agent）；KEK→DEK（组织租户独立 DEK）；出站默认拒绝 |
| 限流与通知 | 共享限流 + 请求体上限；通知三路（SSE/Webhook/事件通道）整合为通知面 |

## 9. 多租户与组织隔离（七层闸门）

租户闸（个人与组织统一为租户编址）→ 域闸 → 主体闸（条目层/原文层各自 access 表）→ 凭证闸（role + visibility_ceiling + 活性）→ 视野档位闸（L1→L5 单调，ceiling 截断）→ 目的闸（allowed_purposes × 声明 purpose）→ 分层闸（sensitive 仅作者 + 逐条 TTL 授权；profile 受众闸）。组织以**成员资格**为唯一接入判据，组织分支不放大敏感，包缺席=fail-closed；full 档叠加 PG RLS 作数据库层第二道闸。

## 10. 质量保障（评测五级 + 门禁）

| 级 | 内容 | 门禁 |
|---|---|---|
| 契约 | 步骤 I/O 断言、信号 schema | CI |
| UI 端到端 | 浏览器 E2E（既有四脚本扩展） | 0.1.0 门槛全绿 |
| 管道 | golden 路由 / recall / injection 真实套件 | CI gate |
| 信号+提示词 | 逐信号 precision/recall；信号组合→决策矩阵；prompt 版本回归 | PR gate |
| Agent 轨迹 + 在线 | 工具选择/预算遵守；生产抽样 judge | 发布 gate + 巡检 |

## 11. 仓库布局与部署

```
metamemory/
  ingress/ agent/ orchestration/ signals/ capabilities/ memory/
  platform/ assets/ eval/ deploy/
```

M1 起新骨架以增量包形式并行（`metamemory/src/metamemory/{orchestration,signals,platform}`），M2 物理归位到上述布局。部署双档一套代码：`server`（独立 API/Worker/推理节点 + Cell 路由基座）与 `local`（嵌入式 PG + 进程内 worker）。容量模型（100PB/100万QPS）按设计推导档独立成章，不作为 0.0.x 验收承诺。

## 12. 覆盖检验补丁落位（70 条检验的 ❌11 + 🔶3 + 🟡18）

| 缺口 | 落位 |
|---|---|
| B20/D2 开源闭源分仓 + 业务增值层承载 | §11 布局：框架+核心同仓开源，业务增值层独立仓（M2 迁移时执行） |
| C4 多 Cell 基座 / C6 容量模型 | §11 部署 + 独立容量章（设计推导档） |
| B24 运维面 / B25 Skill / B29 限流 | §3 I5 / I3 / §8 |
| B9·B10 会话安全规格 | §8 安全行 |
| C9 嵌入模型版本 namespace | §3 D2 投影定义 |
| C12 UI E2E 评测层 | §10 级二 |
| D1 六段签名 / B14 无痕豁免 / C16 SQLite | §2 裁决落定 |
| 🟡18 条落字项 | §5 §8 §9 §10 对应条目已写入正文 |

## 13. 代码处置清单

- **A 迁移保留（~45%）**：domain/protocol/ingest/query/六包/security/client/console/57 测试文件 → 新布局，行为不变。
- **B 内核替换（~30%）**：engine+queue+journal → orchestration durable runtime；GatewayProvider → router；SQLite → 嵌入式 PG；pre_gate+四态 → signals 声明式（行为等价切换，golden 套件验收）；内联 prompt → assets。
- **C 全新建（~25%）**：agent/ · sandbox · 信号动作链（pii 三模式）· eval 扩展 · v1.1 补丁件。
- **D 删除退场**：旧 engine/queue/journal · SQLite 双路径 · 六段签名仪式 · ADR-006 单端点路径 · 内联 prompt。

## 14. 实施路线（每阶段挂评测门禁）

| 阶段 | 交付 | 验收 |
|---|---|---|
| M1 骨架（纯增量） | 新包 + orchestration durable + router + prompts + signals 收编（行为等价） | 基线全绿保持；杀进程重放零丢失；任一记忆可查 prompt 版本与信号留痕 |
| M2 记忆内核 | A 类大迁移 + 事件正本切换 + pii 落盘 + 嵌入式 PG + license 分仓 + 文档修订 | 删投影库重建一致（recall gate）；PII 套件达标；旧库迁移不丢数据 |
| M3 Agent 运行时 | 三常驻流接入 + 工具面 + 人在环 signal + 读侧决策表接 Arbiter | 轨迹评测达标；裁决信号留痕可审计 |
| M4 沙箱 + 补丁件 | 容器池 + 文档解析迁入 + 运维面/Skill/限流/通知面 | injection 套件全拦沙箱；门禁全绿 |
| M5 评测平台 + 清理 | prompt 矩阵 + 轨迹套件 + 在线抽样 + D 类删除 | prompt 改动 PR 自动跑受影响套件；旧代码清零 |
