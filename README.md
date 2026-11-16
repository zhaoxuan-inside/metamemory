# MetaMemory

元记忆，AI 时代的记忆中间层。

当前：[三层记忆本地试用](social-guide.md)——本地自助注册/登录、敏感/实际/画像、用户开启的公开或联系人画像、本人Agent签发/撤销与敏感授权、另行同意的画像供需发现与主动连接。先前直接分享实际记忆的规则已被覆盖；尚不代表完整大众平台或生产上线。

MetaMemory 接收实际信息（add）、保存可追溯的长期记忆，并按任务检索（search/context）。框架与核心开源同仓，业务增值层独立。当前提供 PostgreSQL/pgvector 后端、SQLite 本地后端、标准 MCP、HTTP、可安装 Skill 和客户端采集队列。

**无需配置模型即可使用。** `processing.mode=auto` 在未配置提取模型时使用正式 NLP：Jieba 分词、TF-IDF 关键词、标识符识别、原文分块、关键词共现关联和全文/图谱检索。每条记忆保留来源和原文坐标，标注 `verbatim_only`；置信度 1 表示原文精确对应，不代表事实已经证实。配置模型后，auto 使用提取/NLI 管道；`nlp` 明确禁用模型处理，`model` 要求实际模型，调用失败明确报告。

## 架构

```mermaid
flowchart TD
  Tools[编码工具：MCP / Skill / 生命周期钩子] --> Client[安装式客户端：stdio 桥接 / HTTP / 持久采集队列]
  Tools --> API[FastAPI：认证 / 角色 / 数据域 / 限流 / MCP HTTP]
  Client --> API
  Console[管理控制台] --> API
  API --> Core[核心协议：add / search / context / 治理]
  Core --> DB[(PostgreSQL：记忆 / 任务 / 审计 / Outbox / FTS / pgvector)]
  DB --> Worker[独立 Worker：租约 / 检查点 / 重试 / 通知]
  Worker --> NLP[NLP：原文锚定 / TF-IDF / 共现关联]
  Worker --> Model[可选：提取 / NLI / 嵌入 / 精排]
  NLP --> DB
  Model --> DB
```

生产档 `profile=production` 必须使用 PostgreSQL。API/Worker 可独立扩容，共用 PostgreSQL 和同一 KEK；本地对象目录按部署需要共享。lite 档使用 SQLite/FTS5，适合本地或小规模单主机。已实现的能力与验收边界见 [生产记录](PRODUCTION.md)，历史设计目标与当前实现不能混为一谈。

## 配置、代码、数据分离

| 内容 | 位置 |
|---|---|
| 执行代码 | `metamemory/src`、`metamemory/api`；控制台独立 HTTP 客户端 |
| 版本化定义 | `flows/`、`contracts/`、`schemas/`、`migrations/`，不包含业务种子 |
| 用户配置 | `METAMEMORY_CONFIG` 指定外部 JSON；模板在 `metamemory/config/`，实际配置及密钥不提交 |
| 业务数据 | `storage.data_dir`；默认 `$XDG_DATA_HOME/metamemory` 或 `~/.local/share/metamemory`，容器中为持久数据卷 |
| 客户端数据 | 独立 `data_dir` 或 `$XDG_DATA_HOME/metamemory-client`，包含真实待投递事件 |
| 构建与测试 | 系统临时目录或显式外部构建目录；wheel 输出目录必须在源码树之外 |

配置文件由你手动维护。环境变量覆盖文件；未知参数或无效配置会拒绝启动。配置变更后重启 API 和 Worker。控制台配置只读，密钥不发送给浏览器。

## 部署与接入

1. 按 [部署与备份恢复](metamemory/deploy/README.md) 启动 PostgreSQL、API、Worker，并创建初始 API Key。
2. 按 [编码工具接入](metamemory/deploy/INTEGRATIONS.md) 安装客户端，生成 Codex、Claude Code 或 Cursor 的 MCP 配置，安装 Skill。
3. MCP 提供 `memory.add/search/context/status/manage`、`intent.declare`；HTTP 提供 `/v1/memories`、`/v1/search`、`/v1/context`、任务状态/SSE、治理、审计和凭证生命周期。
4. 采集返回受理状态与 task_id；用 `memory.status` 或客户端 `status --wait` 确认处理完成。Claude Code 钩子支持提交提示前检索、结束时保存实际助手输出。其他工具通过 MCP/Skill 显式调用。

原文列使用 AES-256-GCM，租户 DEK 由外部 KEK 包装。片段、结构化记忆、任务参数与索引仍有明文，需要数据库/卷的访问控制和加密策略。条目遗忘与原文/备份保留是不同生命周期，见部署说明。

## 验证

```bash
python -m pip install --require-hashes -r metamemory/deploy/requirements-dev.lock
python -m unittest discover -s metamemory/tests -t metamemory/tests
ruff check metamemory metamemory_console metamemory-eval
mypy metamemory/src
python metamemory/tools/audit_project.py
python metamemory/tools/build_release.py --out-dir /absolute/external/releases
```

PostgreSQL 测试启动真实 Docker 服务，或使用 `MM_TEST_POSTGRES_DSN` 指定可创建临时数据库的实际服务。CI 的 PostgreSQL 验收要求环境具备 Docker。测试/评测不使用模型、数据库、网络或引擎替身，不附合成黄金集或预计算成绩。未配置模型的三项真实网关测试明确跳过；模型测试使用 `MM_RUN_GATEWAY_TESTS=1`，人工标注效果评测见 [评测说明](metamemory-eval/README.md)。

业务方法遵循六段签名。Agent 禁止 git push，由人工推送。
