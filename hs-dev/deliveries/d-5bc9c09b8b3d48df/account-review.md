# 账号实现审查与处置

本文件记录本轮实际协作，不把角色推断当用户确认，不把静态审查当运行验收。

- 独立工程角色实现AccountAuth/typed Key/共享KDF预算/双后端schema；独立产品角色实现默认账号入口、Agent管理、代理；独立验证角色编写真实HTTP/SQLite/PostgreSQL反例。主实现者统一通过Skill managed apply整合。
- 初次集成真实失败：SameSite序列化大小写与断言不同；prewrite授权解密来源会调用DEK事务，导致递归。修复Cookie输出一致性，并在SQLite先建立事务深度/hooks，授权回调重入时仍检查租约，仅免重复执行同一受信校验；PostgreSQL同样保留租约校验。
- 原旧测试假设普通admin可查全服务指标、代理禁止keys路径；按已提交operator/本人Agent新合同更新，新增反面断言保留。wheel构建成功但测试错误寻址schema成员；改为真实data/share成员后按当前源字节比较。首次PG账号组超30秒保留失败；将测试中的整份README摄取改为明确的短合成来源，保留全部行为、两个后端与断言，既有README端到端测试保留。
- 独立只读复核定位entity节点仍会按tenant命中并改动旧实体，违反单来源receipt。对task凭证显式跳过该节点，新增真实旧entity计数、旧边不变，以及撤销receipt后写事务拒绝且无segment落库的回归。
- 同步强化真实context.config摘要（不只存储快照）、原API任务每节点和写事务的活凭证校验、改密提交前网页会话重验。API写事务按account→key→source锁，匹配改密后撤Agent顺序；receipt按task→receipt→origin→account→source锁。独立审查未声称已复现其他泄露，也未替代实际检查。
- /identity网页输出不含credential_id或web_session_id；高级API保留其原credential_id兼容字段；账号/私有Key类型不由HTTP输入决定。

本轮未迁移旧用户数据、关联同名空间、开放公网注册、push或部署。过程中的额度中断与各角色已完成暂存分别保留；后续代码由主实现者接续，不把中断当完成。

后续同版本检查发现旧API guard在PG下造成MCP整轮超30秒，保留该真实超时。没有改测试期限或缩小SDK用例：授权仅在同一已持有行锁的事务内复用，嵌套仍检查lease，提交/回滚后清除；每个新事务与节点重新验证。实际完整PG MCP四项复验19.112秒通过，并补同一fence跨提交撤销的真实写入反例。
