# 机会发现实现审查与处置

三角色实际分工：独立产品角色实现网页、代理、真实Chrome；工程角色实现服务与两schema；验证角色实现真实HTTP/SQLite/PostgreSQL场景，并独立只读复核工程与接线。Root单一managed apply整合，未由角色直接写产品。

## 实际选择与保持项

- 首片只用既有画像正文，offer/need互补及临时查询，不额外创造公开summary/tags，不强迫查找者公开需求。合作、收藏/反馈保留未来。默认关闭，明确预览当前画像与opaque联系地址，选择1/7/30天，独立revision与profile revision共同约束。
- 无metadata的关闭仍落revision1、kind=null墓碑，防止先发后到的expected0开启覆盖撤回；未虚构用户曾选择供给。现行schema仅在enabled状态要求kind/profile_revision/expires非空。
- 字词域限定ASCII字母/数字词>=2和中文二字，按本地文字包含排序，非多语Unicode转写、语义匹配或资质/真实意图推断。不把SQL LOWER冒充完整Unicode casefold，不为此先读取所有可见正文到Python。
- 底层ReadScope purpose=search仅验证原画像可展示，另叠加opportunity_listings的独立用途、期限与版本；没有调用会写query审计的protocol_search。可见性、用途、来源/账号活性、供需方向、自排除和文字条件都在LIMIT前，当前ID/版本/内容再次复验后才投影地址。

## 独立发现与修复

独立验证角色真实HTTP复现：JSON顶层数组使FastAPI在service前返回422 detail.input，回显合成query sentinel。Root仅为/v1/opportunities/*的RequestValidationError返回固定400/no-store，不影响其他路由既有处理。新增discover/settings各覆盖array与malformedJSON；两后端相同用例中验证无sentinel回显，真实定向复验2项2.921秒通过。

独立只读复核未发现其他确定问题：CAS墓碑、SQL早于LIMIT、自排除owner、最后版本复验、详情地址、无query缓存/任务/模型/旧搜索，以及邀请仅主动点击。没有将这句话当所有竞态的证明；最终仍以同版全回归为准。

真实Chrome发现并修复既有注册后logout只reset表单、未同步二次密码required/hidden的小缺陷；新流程实际退出后直接自然登录检查，不人工dispatch掩盖。查看实际截图又发现离线后成功重试仍留英文Failed to fetch横幅；api网络/响应错误改中文，成功查询清除旧错误状态，并以真实offline→online流程复验。未增加弹窗确认、日志倾倒或技术术语主流程。

## 真实验证与限制

SQLite新增9项6.125秒通过，PostgreSQL9项10.033秒通过；新Chrome11组真实双账号闭环通过，原15+账号9+新11共35组合计20.154秒退出0。修复后仍需最终Skill16命令回归绑定当前源与资料，原255项基线和3项真实模型未配置skip全部保留。wheel只证明核心库/策略/schema的源字节一致，API/网页仍从仓库运行；没有公网部署、公司认证、支付交易或生产规模验收。

补充：机会启用/关闭在同一数据库事务中写入只含profile_id/同意版本/方向的摘要审计，拒绝的CAS不写变更审计；临时query无此审计。首次整轮run-c2c9c2ea907d46eb执行至第7组前后以143中断，未生成完整verification，原因未确定；保留锁与部分日志，resume核验后恢复完整同版检查，不把部分通过当整体通过。
