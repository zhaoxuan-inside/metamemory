# 编码工具接入

客户端安装包包含 CLI、标准 MCP stdio 桥接和 Skill。桥接只通过 HTTP 使用正式服务，不直接打开服务数据库。HTTP 端点 `/mcp` 使用官方 Python MCP SDK 的 Streamable HTTP，认证使用 Bearer API Key；远程接入在 TLS 反向代理后提供，并在服务器 JSON 的 `mcp.allowed_hosts`/`allowed_origins` 中填写实际主机和来源。

## 安装与独立配置

从本仓构建 wheel 并在虚拟环境安装（构建目录和交付目录均放在源码之外）：

```bash
python metamemory/tools/build_release.py --out-dir /absolute/external/releases
python -m pip install --require-hashes -r metamemory/deploy/requirements.lock
python -m pip install --no-deps /absolute/external/releases/metamemory-0.2.0-py3-none-any.whl
```

复制 `metamemory/config/client.example.json` 到个人配置目录；填写 `url`、`api_key_file` 和客户端 `data_dir`。API Key 文件设为 0600。客户端可通过 `MM_CLIENT_CONFIG` 指定文件；不把明文密钥写进工具配置或命令行。

```bash
metamemory-client --config /absolute/config/client.json doctor
metamemory-client --config /absolute/config/client.json capture-file /absolute/project/README.md
metamemory-client --config /absolute/config/client.json flush --wait
metamemory-client --config /absolute/config/client.json recall "当前项目的架构约束"
metamemory-client --config /absolute/config/client.json status TASK_ID --wait
```

采集队列先保存实际事件，再请求远端；离线显示 pending，远端受理显示 accepted，任务完成另行查询。失败不伪装保存成功。`.env`、私钥等凭证文件会拒绝采集，常见密钥字符串会脱敏；只采集用户指定文件或工具提供的事件。默认不扫描磁盘上的历史会话。

## MCP 与 Skill

生成配置片段后，合并进对应工具的配置文件；本命令不覆盖用户现有配置：

```bash
metamemory-client export-config --tool codex --client-config /absolute/config/client.json
metamemory-client export-config --tool claude-code --client-config /absolute/config/client.json
metamemory-client export-config --tool cursor --client-config /absolute/config/client.json
metamemory-client install-skill --target-dir /absolute/tool/skills
```

Codex 输出 `[mcp_servers.metamemory]` TOML；Claude Code/Cursor 输出 `mcpServers` JSON。配置使用当前虚拟环境的 Python 和 `metamemory_client.bridge`，保留凭证文件路径。Skill 安装到 `--target-dir/metamemory/`，已有目录拒绝覆盖。工具侧启用该 Skill 后，开始任务前检索相关记忆，产生可复用决定/约束后保存，并跟踪 task_id。

## Claude Code 生命周期采集

```bash
metamemory-client export-config --tool claude-code --client-config /absolute/config/client.json --hooks
```

输出 `mcp` 和 `settings` 两部分，分别合并到 MCP 配置和 Claude Code settings。`UserPromptSubmit` 检索与实际 prompt 相关的上下文；`Stop` 保存钩子提供的 `last_assistant_message`，标记为未验证观察，循环 Stop 不再次采集。钩子错误进入 stderr，不阻塞编码会话。离线事件恢复联网后运行 `flush` 补传。

MCP 安装本身不会自动采集整个会话。Codex/Cursor 当前使用 MCP + Skill 或显式文件采集；没有宣称实现其全部生命周期钩子。

配置格式参照官方 [Codex MCP 文档](https://developers.openai.com/codex/mcp)、[Claude Code MCP](https://code.claude.com/docs/en/mcp)、[Claude Code hooks](https://code.claude.com/docs/en/hooks) 和 [Cursor MCP](https://docs.cursor.com/context/model-context-protocol)。实际验收使用官方 MCP 客户端连接 HTTP 与独立 stdio 进程；未把桌面 UI 操作当作已验证项。服务自带 OAuth/PKCE 为应用层子集，当前客户端走 API Key，不冒充完整 MCP OAuth 服务。
