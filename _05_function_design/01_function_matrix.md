# 01 功能矩阵与任务卡（_05_function_design）

> 2026-11-17 更新（chg-010，ADR-007）：分层按组合式能力包架构重切，新增 §1 组合式分层功能矩阵与重构任务卡 T-043~T-048；§1a 起 S0 骨架矩阵与历史任务卡保留作溯源。

> 状态：confirmed　更新：2026-11-17
> 2026-11-07 实况校正：历史里程碑不能替代真实依赖验证。当前仅 lite 有装配实现；测试和评测禁止替身。验证状态及限制见 [AUDIT.md](../AUDIT.md)。

## 1. 组合式分层功能矩阵（2026-11-17，ADR-007）

| 层 | 模块/包 | 功能点 | 对应 US |
|---|---|---|---|
| framework | pack.py（新） | PackSpec/ActionSpec 数据契约、拓扑安装器、ActionTable | 全部（组合底座） |
| framework | notify（扩展） | 领域事件通道（outbox event）+ 订阅分发 | US-2/3（跨包反应） |
| substrate | protocol.facade/arbiter/read_policy | add/search 门面、三级裁决、ReadPolicy SPI+scope 注册表 | US-1/4/5/6 |
| substrate | protocol.{authorization,audit,metering,jobs,governance}.events | 授权三元组/审计链/计量/任务收据/manage 四子动词/事件发布 | US-6/7 |
| substrate | domain/ingest/query | 双时态模型、快通道、五路召回、RRF、预算组装（domain 零产品 import） | US-1/8 |
| packs.layering | 六动作 + Layer/Profile 策略 + profile 事件 + 5 表 | 三层记忆/画像/敏感授权 | US-6/7 |
| packs.social | 六动作 + Contact 策略 + relationship 事件 + 2 表 | 联系人关系 | US-3/6 |
| packs.intent | 三动作 + intent.expired 事件 + 能力句柄 | 意图状态机（双入口/确认卡/配额） | US-3 |
| packs.opportunity | 四动作（六段化）+ listing 事件 + capability | 供需发现 | US-3 |
| packs.followup | 三动作（六段化）+ capability 复用 | 线索跟进 | US-3 |
| packs.identity | auth 路由 + OAuth/PKCE + credential 事件 + auth 表 | 自助账号/会话/Agent 签发 | US-4/6 |
| shells | api/console/client/mcp | 路由/工具/白名单/页面从 ActionTable+pages 生成 | US-4 |

### T-043 R1 动作表（2026-11-17 立项）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory_framework/pack.py`（新）、`api/app.py`（call_protocol 查表）、`api/mcp.py`、`metamemory_client/mcp_contract.py`、`metamemory_console/server.py` |
| 产出 | ActionSpec/ActionTable；21 动词白名单/角色表/前缀 importlib 分派删除；MCP 工具与 console 白名单由表生成；build_context 下沉基底 |
| 验收方式 | 全量测试绿 + 行为等价（动词/错误码逐一对照） |
| 依赖 | ADR-007 | 预估 5min |

### T-044 R2 组合根类型化

| 字段 | 内容 |
|---|---|
| 涉及文件 | `bootstrap.py`（Kernel dataclass）、`domain/persist.py`（卸 feature DDL）、`schemas/`（按包归属） |
| 产出 | Kernel 类型化组合根；包拓扑安装；各包 schema 自装载；bootstrap→api 反向 import 消除 |
| 验收方式 | test_bootstrap + 全量测试绿 |
| 依赖 | T-043 | 预估 5min |

### T-045 R3 读策略 SPI

| 字段 | 内容 |
|---|---|
| 涉及文件 | `protocol/read_policy.py`（新）、`domain/repository.py`（断 import）、`domain/search.py`、`protocol/access.py`（瘦身）、`packs/layering/policy.py`（Layer/Profile 策略） |
| 产出 | ReadPolicy SPI + PolicyRegistry + scope 注册表；domain→protocol 倒置消除；arbiter 预筛同源 |
| 验收方式 | 三层/社交/画像全部测试绿 + 策略缺席 fail-closed 反证测试 |
| 依赖 | T-044 | 预估 5min |

### T-046 R4 packs 物理归位

| 字段 | 内容 |
|---|---|
| 涉及文件 | `protocol/{layers,social,intents,opportunities,followups}.py` → `packs/*`、各包 `__init__.py`（PackSpec+capability）、`api/app.py`（壳化） |
| 产出 | 六包归位；Opportunity/Followup 动作六段化注册；layers._opportunity_view/social_intents 表读耦合改 capability handle |
| 验收方式 | 全量测试 + 四个浏览器端到端脚本 + PG 复验子集 |
| 依赖 | T-045 | 预估 5min |

### T-047 R5 领域事件

| 字段 | 内容 |
|---|---|
| 涉及文件 | `framework/notify/notify.py`（event 通道）、`queue/worker.py`（订阅分发）、各包 PackSpec events_subscribe |
| 产出 | EventBus 同事务发布+至少一次分发；首批订阅（profile.published→机会可用性、memory.hard_forgotten→源失效） |
| 验收方式 | 事件同事务性/失败退避/超限复核测试 |
| 依赖 | T-046 | 预估 5min |

### T-048 R6 收口

| 字段 | 内容 |
|---|---|
| 涉及文件 | `config.py`（pack section 透传）、`metamemory_console/server.py`（manifest 化）、`tools/gen_method_idx.py`、`tools/audit_project.py`（import 方向规则） |
| 产出 | 配置分节到包；console 由 pages 生成；_07 重生成；边界审计规则生效+反证 |
| 验收方式 | 全量门禁 + audit_project 反证（坏 import 必红） |
| 依赖 | T-047 | 预估 5min |

## 1a. S0 骨架功能矩阵（2026-09-27，历史溯源保留）

| 模块 \ 层 | app（编排/入口） | domain（data） | common（algorithm） | infra |

| 模块 \ 层 | app（编排/入口） | domain（data） | common（algorithm） | infra |
|---|---|---|---|---|
| framework.container | run_step（容器五段执行编排） | resolve_policy（策略路由） | — | unified_method AOP 包装 |
| framework.contract | — | extract_by_mappings / flatten_by_mappings / assert_fields | — | — |
| framework.engine | validate_graph / GraphExecutor.run | check_no_silent_default | detect_cycle | — |
| framework.stores | — | — | cosine_top_k | 内存 Cache/Vector/Queue/Lock/PubSub 实现 |
| framework.adapters | — | — | — | GatewayProvider（OpenAI 兼容 HTTP，唯一路径） |
| framework.{security,registry,observe} | — | register_step / lookup | — | TenantCtx / Metrics 门面 |
| core.protocol | protocol.add / protocol.search / Arbiter.decide | purpose_gate / coarse_filter / fine_check | — | 授权三元组模型 |
| core.ingest | ingest 流程步骤编排（extract_deep） | fastpath_store / normalize_event / segment_units / pre_gate / dedupe_route / select_worthiness / verify_entailment / route_score | anchor_span | — |
| core.query | query.recall | merge_candidates | rrf_fuse / budget_pack | — |
| core.domain | — | 模型定义（豁免：dataclass） | — | — |
| api | REST handler（豁免六段签名） | — | — | — |

每个功能点可追溯到 _01 用户故事：US-1（接收/查询管道）、US-4（四动词协议面）、US-5/6（裁决与目的闸）、US-7（审计计量）、US-8（lite 档降级）。

## 2. 任务卡（S0 骨架，编号即 P7 执行顺序）

### T-001 六段支撑类型（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/src/metamemory_framework/container/types.py` |
| 产出 | Context/TenantCtx/Metrics/Evolution/OutputMap 类型契约（ADR-001） |
| 验收方式 | tests/test_container.py::test_types |
| 依赖 | — | 预估 5min |

### T-002 unified_method 装饰器 + AOP 计时（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `container/signature.py`、`registry/registry.py`、`observe/metrics.py` |
| 产出 | boolean 六段方法注册 + 进出入计时/日志自动写 metrics（业务零埋点） |
| 验收方式 | test_container.py::test_unified_method_aop |
| 依赖 | T-001 | 预估 5min |

### T-003 数据契约映射器（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `contract/mapper.py`、`contract/assertor.py` |
| 产出 | extract_by_mappings / flatten_by_mappings / assert_fields（JSONPath 简化实现，含 required/default/类型断言） |
| 验收方式 | test_mapper.py |
| 依赖 | — | 预估 5min |

### T-004 异常策略引擎 + Undecidable（US-7）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `container/policy.py` |
| 产出 | 错误类型×处置表（retry/fallback/reply/review/**abstain**/dead_letter）；abstain 原因码必填 |
| 验收方式 | test_policy.py |
| 依赖 | T-001 | 预估 5min |

### T-005 五段执行 runner（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `container/runner.py` |
| 产出 | ①提取→②封装→③操作→④拍平→⑤异常策略；判定型步骤补 confidence |
| 验收方式 | test_container.py::test_runner |
| 依赖 | T-002/003/004 | 预估 5min |

### T-006 流程图模型 + 编译校验（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `engine/graph.py` |
| 产出 | 六型节点/条件边模型；detect_cycle；check_no_silent_default；validate_graph（图约束①-⑤） |
| 验收方式 | test_graph.py |
| 依赖 | — | 预估 5min |

### T-007 lite 内嵌执行器（US-1/8）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `engine/executor.py` |
| 产出 | 就绪集调度/条件推进/检查点（内存态，SKIP LOCKED SQL 留 full 档） |
| 验收方式 | test_graph.py::test_executor |
| 依赖 | T-005/006 | 预估 5min |

### T-008 Store 9 槽位 + 内存降级（US-8）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `stores/interfaces.py`、`stores/fallbacks.py` |
| 产出 | 9 Protocol + InMemory 实现（含 cosine_top_k）；档位装配 |
| 验收方式 | test_stores.py |
| 依赖 | — | 预估 5min |

### T-009 推理双通道骨架（US-4）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `adapters/inference.py`、`security/context.py` |
| 产出 | InferenceProvider 协议 + Embedded(Gateway) 骨架；TenantCtx contextvar |
| 验收方式 | test_stores.py::test_provider_fallback |
| 依赖 | T-001 | 预估 3min |

### T-010 领域数据模型（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/domain/models.py` |
| 产出 | MemoryEpisode/Segment/MemoryEntry/AssociationEdge/Intent/PublishedItem/AuthorizationRecord |
| 验收方式 | test_domain.py |
| 依赖 | — | 预估 5min |

### T-011 VisionArbiter（US-5/6/7）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/protocol/arbiter.py`、`protocol/authorization.py` |
| 产出 | coarse_filter（租户+档位）→ fine_check（规则）→ purpose_gate（允许目的集×声明目的）；decide 编排 |
| 验收方式 | test_arbiter.py |
| 依赖 | T-010 | 预估 5min |

### T-012 协议门面（US-4）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/protocol/facade.py` |
| 产出 | protocol.add（快通道+入队+202 语义）/protocol.search（召回+裁决出口）——业务层唯一 import 面 |
| 验收方式 | test_protocol.py |
| 依赖 | T-011 | 预估 5min |

### T-013 接收管道步骤族（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/ingest/steps.py`、`ingest/fastpath.py` |
| 产出 | fastpath_store/normalize_event/segment_units/pre_gate/dedupe_route/select_worthiness |
| 验收方式 | test_ingest.py |
| 依赖 | T-010 | 预估 5min |

### T-014 提取/校验/四态路由（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/ingest/extract.py` |
| 产出 | extract_deep（网关失败→DependencyError 降级链）/anchor_span/verify_entailment/route_score（四态含 abstain） |
| 验收方式 | test_ingest.py::test_route_score_abstain |
| 依赖 | T-013 | 预估 5min |

### T-015 建网组织（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/ingest/organize.py` |
| 产出 | organize_links：双时态落库+时序/情境边（确定性算子） |
| 验收方式 | test_ingest.py::test_organize |
| 依赖 | T-014 | 预估 5min |

### T-016 查询读路径（US-1/2）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/query/recall.py`、`query/fusion.py`、`query/express.py` |
| 产出 | merge_candidates（五路骨架：词面/episode/时间线，向量图留位）/rrf_fuse/budget_pack（rerank 可降档开关，C-G） |
| 验收方式 | test_query.py |
| 依赖 | T-010 | 预估 5min |

### T-017 ingest 流程定义（US-1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/flows/core/ingest.json` 等（JSON 数据化流程图，无 YAML 解析依赖） |
| 产出 | 六型节点示例+abstain 汇聚节点（过 validate_graph）；contracts/ingest_extract_deep.json 契约样例 |
| 验收方式 | test_flows.py（装载+编译校验+契约断言） |
| 依赖 | T-006 | 预估 5min |

### T-018 DDL（US-7/8）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/schemas/framework_tables.sql`、`schemas/core_tables.sql` |
| 产出 | 框架表（tasks/task_steps/pipelines/…）+ 核心表（附录 A 双时态组） |
| 验收方式 | 评审对照 _06/02 §3 |
| 依赖 | — | 预估 5min |

### T-019 api 受理面（US-4）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/api/app.py` |
| 产出 | POST /v1/memories（202+task_id）/search/context/manage 路由（豁免签名，FastAPI 可选依赖） |
| 验收方式 | 无 fastapi 时跳过导入测试；契约见 _06/01 |
| 依赖 | T-012 | 预估 5min |

### T-020 组合根 + pyproject（US-8）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/bootstrap.py`、`pyproject.toml` |
| 产出 | 档位装配→注册步骤→装载流程→serve |
| 验收方式 | python3 -c import 冒烟 |
| 依赖 | 全部 | 预估 5min |

### T-021 测试套件收口（全 US）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/tests/`（unittest，零依赖） |
| 产出 | 上述验收测试全绿 |
| 验收方式 | `python3 -m unittest discover -s metamemory/tests` |
| 依赖 | T-001~019 | 预估 5min |

### T-022 索引登记（SOP）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `_07_method_idx.json`、`_09_project_dict.json`、`_10_change_log.json`、`_00_project_idx.json` |
| 产出 | 方法/词条/变更全量登记，stats 同步 |
| 验收方式 | JSON 可解析 + 与代码对照 |
| 依赖 | T-021 | 预估 5min |

### T-023 调用缓存 llm_calls 幂等重放·lite 版（M1，US-1，已完成 2026-09-27）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/src/metamemory_framework/stores/sqlite_impl.py`、`src/metamemory/ingest/extract.py`（_complete_cached 接入）、`bootstrap.py` |
| 产出 | CallCache（键 = node_id+input_hash+prompt_version，命中回填不重复付费）；extract_deep 经缓存调用推理 |
| 验收方式 | test_cache.py（同输入二次调用 provider 仅 1 次 / 异构输入 miss / prompt 版本隔离 / 无缓存直连） |
| 依赖 | T-014 | 预估 5min |

### T-024 租约 + SKIP LOCKED 派发·full 档（M1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `data/framework_tables.sql`（task_steps 租约列已定）；新增 `src/metamemory_framework/queue/dispatch.py` |
| 产出 | PG SKIP LOCKED 就绪派发 SQL + worker 心跳续租（30s/90s）+ 过期重派；run_flow 签名不变 |
| 验收方式 | 并发双 worker 同节点无双持（集成测试） |
| 依赖 | T-007 | 预估 5min/步 |

### T-025 llm_calls 表持久化（M1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `data/framework_tables.sql`（llm_calls 已定）；CallCache 增 PG 后端 |
| 产出 | 缓存落 llm_calls 表（UNIQUE(node_id, input_hash, prompt_version)），lite/PG 双实现同接口 |
| 验收方式 | 崩溃重放：重启后同键命中 |
| 依赖 | T-023 | 预估 5min |

### T-026 三层通知（M1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | 新增 `src/metamemory_framework/notify/`（advance/progress/webhook） |
| 产出 | 推进（pg_notify+扫描兜底）/进度（pub/sub→SSE Hub）/回调（Webhook 签名+重试队列） |
| 验收方式 | 子节点完成→父推进同事务；Webhook at-least-once |
| 依赖 | T-024 | 预估 5min/通道 |

### T-027 观测全指标 + abstain/default 告警（M1）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory_framework/observe/metrics.py` 扩展 |
| 产出 | fw_step_duration/errors/retry/dead_letter/**abstain**/**default_path**/queue_depth/task_e2e/cost 全指标 + OTel span 挂载 |
| 验收方式 | 弃权率突升与 default 命中告警演练（框架 LLD §十） |
| 依赖 | T-005 | 预估 5min |

## 3. 里程碑

| 里程碑 | 包含任务 | 完成标志 |
|---|---|---|
| M0 骨架可用（本切片） | T-001~T-022 | 测试全绿；lite 内嵌执行器跑通 ingest YAML；202 受理语义成立 |
| M1 框架全量（对齐框架 LLD） | fork/loop/subflow+三层通知+租约/调用缓存 | 混沌套件 0 丢失；崩溃第 k 轮续跑 |
| M2 理解闭环（切片 S1） | 强模型提取/NLI/黄金集门禁 | 忠实率 ≥90% 才发；唤起 P99<300ms |
| M3 信任完整（切片 S2） | RLS/授权全量/意图状态机/血缘回溯 | 裁决器越权用例零放行 |
| M4 网络+开发者面（切片 S3） | MCP/SDK/L4 发布/计量对账 | 目的闸+Agent 治理基线通过 |


### T-028 配置面（2026-09-27 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory/src/metamemory/config.py`、`tests/test_config.py`、`bootstrap.py` |
| 产出 | MetaMemoryConfig（profile/quota/recall/memory/governance 五段，默认值全部取自文档族裁定）+ JSON 文件/环境变量装载 |
| 验收方式 | test_config.py（默认值/往返/档位校验/env 覆盖） |
| 依赖 | — | 预估 5min |

### T-029 评测项目骨架（2026-09-27 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory-eval/{README.md,run_eval.py,harness.py,eval_config.json,datasets/*}` |
| 产出 | 同级评测项目：golden（四态路由 63 条）/recall（40 题含拒答）/injection（12 条）三套件 + 报告 + 阈值门禁 |
| 验收方式 | `python3 metamemory-eval/run_eval.py --gate` 全 PASS |
| 依赖 | T-020 | 预估 5min |

### T-030 评测驱动缺陷修复（2026-09-27 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/ingest/{steps.py,fastpath.py}`、`src/metamemory/domain/store.py`、`src/metamemory/query/recall.py`、`src/metamemory/protocol/facade.py` |
| 产出 | 修复：①单句内容自查重（dedupe 排除自身 episode，索引改 hash→列表）②身份词污染排序（全文路仅按内容重叠，CJK bigram 切词）③merge 丢各路排序（paths 真排序直供 RRF）④search top_k 契约落地⑤时间线路相关性过滤（拒答语义） |
| 验收方式 | 102 单测全绿 + eval GATE PASS（recall@5 90.6%，首轮为 0%） |
| 依赖 | T-029 | 预估 5min |


### T-031 ADR-006 单一最佳路径（2026-09-27 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `_03/ADR-006-best-path-only.md`、`src/metamemory/ingest/extract.py`、`src/metamemory_framework/adapters/inference.py`、`flows/core/ingest.json`、`contracts/ingest_extract_deep.json` |
| 产出 | 删除 extract_lite 降级、推理双通道自动互切、degraded 降档语义；GatewayProvider 真实 HTTP（OpenAI 兼容，stdlib urllib，绕过环境代理） |
| 验收方式 | test_stores（假 OpenAI 端点 HTTP 往返/未配置显式失败/拒连 DependencyError）；102 单测 + eval GATE PASS |
| 依赖 | T-014 | 预估 5min |

### T-032 Web 管理控制台（2026-09-27 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory_console/{server.py,static/index.html,README.md}`、`tests/test_console.py` |
| 产出 | 同级管理平台：可视化配置（五段配置表单保存即生效，网关热重建+持久化）+ 可视化追踪（任务/节点级状态机与输出、复核队列、指标 SVG 图）、检索验证、评测基线面板 |
| 验收方式 | test_console（真实 HTTP 冒烟 6 例） |
| 依赖 | T-020 | 预估 5min |

### T-033 评测/索引同步（2026-09-27 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory-eval/harness.py`（真实网关与外部人工标注集）、`_07_method_idx.json`（28 方法，extract_lite 移除） |
| 产出 | 当前评测仅使用真实网关，原替身/合成集已在 chg-008 移除；_07 重生成 |
| 验收方式 | eval GATE PASS（路由 100%/recall@5 90.6%/拒答 100%/拦截 100%） |
| 依赖 | T-031 | 预估 5min |

### T-034 三分离地基：配置外置 + SQLite 真源（2026-11-04 交付，chg-005）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `src/metamemory/config.py`（storage/notify 段）、`config/metamemory.example.json`、`schemas/sqlite_{framework,core}_tables.sql`、`src/metamemory/domain/persist.py` |
| 产出 | 配置发现链 env>config 文件>默认；PersistentMemoryStore 写穿+重启重建；数据落 var/（gitignored），代码目录零数据零配置 |
| 验收方式 | test_persist（重启往返/supersedes 持久/灰硬遗忘/并发写穿 6 例） |
| 依赖 | T-020 | 预估 5min |

### T-035 M1 框架全量：任务日志/租约/调用缓存/通知/观测（2026-11-04 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `framework/queue/dispatch.py`（SqliteTaskJournal 租约 CAS）、`framework/queue/worker.py`、`framework/stores/sqlite_impl.py`（9 槽位 SQLite 件）、`framework/notify/notify.py`、`framework/observe/metrics.py`、`engine/executor.py`（检查点/租约/通知钩子） |
| 产出 | 崩溃续跑（task_steps 重建游标）；并发零双持；llm_calls 持久缓存（重启同键命中）；三层通知（advance 落库/progress 总线/webhook HMAC+退避）；全指标 snapshot/prometheus |
| 验收方式 | test_dispatch（崩溃续跑/租约/队列 CAS/通知三路/指标 14 例） |
| 依赖 | T-034 | 预估 5min |

### T-036 M3 信任完整：治理四子动词/血缘/意图/审计/计量（2026-11-04 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `protocol/governance.py`、`protocol/intents.py`、`protocol/audit.py`、`protocol/metering.py` |
| 产出 | correct（supersedes+血缘 BFS+recompute 管道）/visibility（升档确认+L4 投影+降档撤回）/authz/forget（gray 可恢复+hard 级联）；意图状态机（双入口/确认卡/G3 配额/TTL 扫描）；审计链防篡改+verify；四维计量 |
| 验收方式 | test_governance（治理/血缘/审计防篡改/意图状态机 17 例） |
| 依赖 | T-035 | 预估 5min |

### T-037 M2 理解闭环：网关 NLI/语义向量/rerank（2026-11-04 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `ingest/extract.py`（NLI 网关裁判）、`ingest/embedding.py`、`query/rerank.py`、`adapters/inference.py`（embed/任务标记）、`flows/core/ingest.json` v2 |
| 产出 | NLI=LLM 裁判（缓存幂等/解析失败转复核）；语义向量写侧（ingest 流程 v2）+读侧（相关性地板 semantic_min_score）；精排组件（配置即启用） |
| 验收方式 | test_m2（rerank/embed/网关 embeddings 7 例）；eval GATE PASS 数字与基线一致 |
| 依赖 | T-034 | 预估 5min |

### T-038 M4 开发者面：MCP/verify/grep/L4 生成/巩固管道（2026-11-04 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `api/mcp.py`（JSON-RPC 2.0 工具面+注入防御分隔符）、`protocol/governance.py`（generate_l4/降档撤回）、`ingest/consolidate.py`（强度衰减/折叠盘点/模式归纳 R1 门/图清理） |
| 产出 | MCP-001 五工具（intent.* 永远产候选）；search verify 精确验证模式；L4 生成/发布分离（draft 显式 pending）；consolidate 流程步骤全量 |
| 验收方式 | test_api（MCP 4 例）+ test_governance（血缘/模式归纳） |
| 依赖 | T-036/T-037 | 预估 5min |

### T-039 API 全量路由 + 认证（2026-11-04 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `api/app.py`（21 路由重写）、`security/keys.py`（ApiKeyStore，key 即查询者）、`api/mcp.py` |
| 产出 | memories/history/context/manage/intents+confirm-card/tasks(运行+查询)/tasks/events(SSE)/audit(+verify)/metering/metrics(Prometheus)/mcp；Bearer key 认证（零配置引导期放行默认租户）；grep NDJSON 稳定行契约 |
| 验收方式 | test_api（REST 8 例 + MCP 4 例 + 认证 1 例，fastapi TestClient 进程内） |
| 依赖 | T-038 | 预估 5min |

### T-042 档位边界缺口消解（2026-11-07 交付，chg-007）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `ingest/entity.py`（实体三态）、`api/oauth.py`（PKCE）、`observe/otel.py`（OTLP 导出）、`queue/worker.py`（schedules）、`data/framework_tables.sql`（RLS/分区） |
| 产出 | 实体统一 match/new/abstain（弃权=新建+审计）+ 实体多跳图扩散 + ingest 流程 v3；OAuth2+PKCE Agent 授权流（单次码/S256/agent key 签发）；OTel OTLP/HTTP JSON 导出（配置化关闭）；schedules lite（config jobs + worker + kv 断点）；PG RLS 策略 + 审计/计量月分区 DDL |
| 验收方式 | test_boundary_gaps 9 例（三态/图扩散/持久往返/OAuth 全流程+重放/OTLP 载荷/定时断点） |
| 依赖 | T-041 | 预估 5min |

### T-041 需求↔实现差距审计与消解（2026-11-06 交付，chg-006）

| 字段 | 内容 |
|---|---|
| 涉及文件 | fastpath/facade/arbiter/governance/organize/recall/executor/dispatch/worker/keys/crypto/dek/persist/app.py + 双 DDL |
| 产出 | IDEM-4090 幂等冲突/原 task_id 重放/读路径全量经裁决器/scope 三重面/意图三分/grep 原文捞回/真矛盾挂起 GOV-4230/硬遗忘血缘级联/低置信与挂起发布门/key 角色与限流/受理面校验/importBatch/vision_rules 数据化/DEK-KEK 两层 AES-GCM 原文层加密/备份演练件 |
| 验收方式 | test_p1_gaps 6 例 + test_security 9 例 + P0 合同 6 例；185 全测绿；AES 与参考实现边界矩阵一致 |
| 依赖 | T-040 | 预估 5min |

### T-040 控制台接线 + SOP 收口（2026-11-04 交付）

| 字段 | 内容 |
|---|---|
| 涉及文件 | `metamemory_console/server.py`（build_context 复用/治理与流程面板/审计意图计量视图）、`_07`（47 方法重生成）、`_10`（chg-005）、`_00` 同步、README |
| 产出 | 控制台配置持久化出代码目录（config 文件发现链同源）；面板补治理/审计/意图/计量；SOP 全量留痕 |
| 验收方式 | test_console 6 例真实 HTTP 冒烟 + 全量 164 测试绿 + eval GATE PASS |
| 依赖 | T-039 | 预估 5min |
