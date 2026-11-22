# 部署、升级与恢复

默认生产编排为 PostgreSQL 17 + pgvector、独立 API、独立 Worker。模型为可选配置；未配置时通过正式 NLP 保存、整理及关联记忆。SQLite 保留为本地 lite 后端，SQLite WAL 文件只放本机可靠磁盘，不能放 HGFS/NFS/SMB。

## 首次部署

将 `metamemory/config/metamemory.production.example.json` 和 `metamemory/deploy/.env.example` 复制到源码树之外。JSON 由你手动配置，`processing.mode` 默认 auto；NLP 模式无需模型地址。模型模式填写 inference 的实际网关、模型、密钥、嵌入及精排模型。PostgreSQL `vector_dimensions` 必须等于实际嵌入维数（1..2000）。

环境文件填写：`METAMEMORY_CONFIG_FILE` 为 JSON 的绝对路径；`POSTGRES_PASSWORD` 为自设强密码；`METAMEMORY_STORAGE_POSTGRES_DSN` 指向容器网络的 postgres 主机、metamemory 数据库/用户，并使用相同密码；`METAMEMORY_KEK` 为 32 随机字节的 64 位 hex。密码若用于 URI 必须编码，或使用 libpq conninfo 格式。配置和环境文件设为 0600，KEK 另存于安全备份。

```bash
python -c 'import secrets; print(secrets.token_hex(32))'
docker compose --env-file /absolute/config/metamemory.env -f metamemory/deploy/compose.yaml build
docker compose --env-file /absolute/config/metamemory.env -f metamemory/deploy/compose.yaml up -d
# 明文管理员 key 仅此次输出，安全保存；随后签发 agent/reader key
docker compose --env-file /absolute/config/metamemory.env -f metamemory/deploy/compose.yaml run --rm api --create-key --tenant YOUR_TENANT --domain YOUR_DOMAIN --actor admin
```

生产编排默认只绑定 127.0.0.1:8000。远程用户接入由实际部署的 TLS 代理提供，配置实际 MCP Host/Origin 白名单。`/health/live` 检查进程；`/health/ready` 检查数据库、Worker 心跳和模式必需配置。模型配置存在不等于供应商可用或效果已达标，启用模型后执行真实网关测试和业务评测。

API/Worker 以非 root 用户、只读根文件系统运行，数据在持久卷；数据库不映射宿主端口。基础镜像固定摘要，Python 依赖锁定版本和哈希。升级前同时备份数据库与 KEK；新版本启动自动应用带校验和的迁移，也可先运行 `--migrate`。修改已应用迁移会拒绝启动，变更应追加版本。回滚破坏性 schema 变化使用旧镜像与对应备份恢复。

API/Worker 可增加副本，共用同一 PostgreSQL 和 KEK；当前未部署 PostgreSQL 自动故障切换，数据库 HA/WAL 归档/PITR 由目标环境提供。原文在数据库内，文件对象槽位采用本地存储；需要跨主机使用该槽位时挂载可靠共享对象目录。不要为各节点分别自动生成 KEK。

## 备份与实际恢复

```bash
docker compose --env-file /absolute/config/metamemory.env -f metamemory/deploy/compose.yaml exec -T api python bootstrap.py --backup
```

PostgreSQL 使用镜像内真正的 pg_dump 生成 custom `.dump`，SQLite 使用在线 backup API 生成 `.db`。备份在数据卷 backups/，迁移到外部安全备份空间；独立保存 KEK，数据库备份不含 KEK。恢复演练：

1. 暂停流量及 Worker；在 PostgreSQL 创建空数据库。
2. `pg_restore --exit-on-error --dbname=目标数据库 备份.dump`；不覆盖仍接收写入的数据库。
3. 配置 DSN 指向恢复库，注入相同 KEK；使用匹配镜像执行 `--check`。
4. 启动 API/Worker，检查原文能解密、检索能返回、审计链完整；确认后恢复流量。

SQLite 恢复需要停止全部写进程，使用备份生成新的完整数据目录并保留原 KEK，避免把旧 WAL 文件与恢复主库混用。定期实际记录恢复耗时；当前验证不推导你的 RPO/RTO。

## 运维与权限

首个管理员从 CLI 创建。`POST /v1/keys` 签发角色凭证，`GET /v1/keys` 查看无明文列表，`DELETE /v1/keys/{key_id}` 撤销；限定租户和数据域。审计/计量/指标仅管理员访问。服务端统一限流、请求大小上限、持久任务与 SSE、数据库事务、Worker 租约及写入围栏保护重试和恢复。

`--role api|worker|all` 分离进程。SIGTERM 等待活动任务清理；编排给予 Worker 190 秒优雅退出。查询管理台：`python metamemory_console/server.py --api-url http://127.0.0.1:8000 --port 8100`。管理台不另开数据库。

原文列加密不等于全库加密；任务参数、索引及客户端待投递事件可能含明文。数据卷和数据库纳入部署环境的访问控制、磁盘加密和保留策略。`manage.forget` 清理结构化条目及其索引/关联，原始证据、审计、客户端队列与外部备份保留须按各自生命周期处理。

## 规模部署骨架（chg-014，ADR-012）

单 cell 验收档即上文 compose.yaml。多 cell 拓扑见 `compose.scale.yaml`（gateway + 租户目录 + N cell）——**这是"接口就绪"的部署位，不是已完成验收**：

1. 每 cell 一套 `PG + API + Worker`，共用同一 KEK 体系但各自独立 DEK；配置从 `cell-a.example.json`/`cell-b.example.json` 复制（含 `cell.mode=cell` 与目录 DSN）。
2. 租户目录：`TenantDirectory.ensure_table(dsn)` 建表；租户注册流程写入 `tenant_directory(tenant_id, cell_id)`。cell 内 API/Worker 对非本 cell 租户返回 `421 MISDIRECTED`（`x-mm-target-cell` 指示目标）。
3. gateway：`gateway.conf` 为转发结构骨架，**目录路由适配待接**（njs/lua 查目录或 auth_request 边车）；未接线前网关返回 501，单 cell 直连 cell API。
4. 运维监控：console `/ops` 页 + `/v1/ops/*`（operator 凭证）；各 cell 通过 `POST /v1/ops/ingest` 推送指标/状态到运维库，跨 cell 聚合依赖该推送开启。
5. PG 分区基座（audit_log_p / metering_events_p，DEFAULT 分区）随 init 自动应用；月分区创建与既有普通表的在线切换（新表+回填+改名）属维护窗口操作，本仓不自动执行。
6. 原文对象化（`storage.episodes_in_object_store`）默认 off；开启需对象存储适配器（ShardedFsObjectStore 为单机布局，S3/MinIO 适配器待接）接入并另行验收。


## 租户迁移（chg-019，ADR-012 运维面）

cell 间租户搬迁三动词（L1 触发前必须就绪的运维能力）：

1. **停写排干**：源 cell 维护模式（停 API 写入），Worker 排干在途任务。
2. **导出**：`python -m bootstrap --config cell-a.json --tenant-export t_xxx --export-file /exchange/tenant-t_xxx.jsonl`——动态发现全部 tenant_id 域表（schema 演进自适应），逐行 JSONL（BLOB→base64 标记串）；个人租户搬迁自动拉取其成员关系引用的 orgs 父行。
3. **导入**：目标 cell `python -m bootstrap --config cell-b.json --tenant-import --export-file /exchange/tenant-t_xxx.jsonl`——FK 拓扑序回放，`ON CONFLICT DO NOTHING` 幂等（断点重跑安全）；真实写入计数输出供审计核对。
4. **切流**：`python -m bootstrap --config cell-b.json --tenant-switch t_xxx --cell-id cell-b`——目录库 `tenant_directory` 行 upsert（原子切点；回滚=切回）。目录 TTL 缓存 30s 内收敛。
5. 校验后源 cell 放量回收（数据保留一个观察期再清理）。

纪律：导出/导入自设租户上下文（RLS FORCE 下 app 角色可跑）；搬迁窗口内工具是唯一合法越墙面，动作在审计面登记。工具不做双写。

验证命令与当前证据见 [生产记录](../../PRODUCTION.md)，工具接入见 [INTEGRATIONS.md](INTEGRATIONS.md)。
