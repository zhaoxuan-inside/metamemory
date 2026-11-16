# MetaMemory 控制台

控制台只提供静态页面和 HTTP 代理。所有业务数据、认证、任务及检索都来自正式 API，不装配第二套仓储或引擎。

先启动 API/Worker，并通过 `metamemory/bootstrap.py --create-key` 在本机创建真实凭证，再执行：

```bash
python3 metamemory_console/server.py --api-url http://127.0.0.1:8000 --port 8100
```

在页面输入 API Key。Key 仅保存在页面内存，不写入浏览器持久存储。业务请求保留该凭证，由 API 执行统一鉴权。写入返回受理任务，Worker 异步理解，失败显示实际失败状态。

总览、任务和复核记录按发行 key 所属租户和数据域查询；模型密钥、数据库 DSN 和 Webhook secret 不返回浏览器。部署配置只读，修改后同时重启 API/Worker；控制台不会声称跨进程热更新已生效。

测试启动真实 API 和控制台 HTTP 服务，使用真实数据库、鉴权和 Worker，不替换网络响应或推理实现。
