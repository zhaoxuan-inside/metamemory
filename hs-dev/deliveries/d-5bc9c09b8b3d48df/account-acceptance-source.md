# 下一阶段验收建议（未执行）

1. 两个匿名用户注册，客户端不能指定tenant/actor/owner/role；opaque身份不含用户名/邮箱，无法碰撞既有CLI身份；注册竞态只创建一个同名账户。
2. 真实密码KDF验证正误、独立salt、unicode与长口令、参数格式升级；数据库/日志/回调/OTel/响应无口令与session token；未知用户走同级受限验证路径。
3. 注册/登录匿名路由只开放自身；错密码、未知用户名统一拒绝；共享限流跨两个真实API进程有效，KDF并发预算可测，不以假延迟或mock通过。
4. 真实浏览器验证Secure/HttpOnly/SameSite、刷新、到期、注销、会话轮换、无localStorage/sessionStorage/URL凭证、CSRF/跨站Origin拒绝、双凭证冲突拒绝。
5. 两个账号相同显示名也不能跨owner读actual/sensitive；Human管理本人，自己的Agent默认actual、敏感精确授权及到期撤销，他人Agent仅已启用profile，含direct/grep/history/task/SSE缓存/模型出站。
6. 用户创建Agent Key不能选择Human/operator/其他owner；列表不出现网页登录会话秘密；他人key_id不可撤销。注销网页不会暗中吊销长期Agent Key，独立撤销立即生效。
7. 注册用户访问全局metrics/audit.verify/全平台maintenance必须403；现有CLI Key仍能认证本人数据，operator特权必须显式授予且有测试。
8. 实际Console代理Cookie/Set-Cookie/CSRF往返完整，DELETE正确，拒绝任意代理、跨主机重定向和泛CORS；页面切换清除旧状态。
9. 任务排队后注销/期满，失效任务不再出站/读取；已保存原文不丢失；随后另一有效用户的任务和periodic仍能执行（覆盖当前context_factory整批阻断缺陷）。无失效重试刷日志的热循环。
10. SQLite和真实PostgreSQL均验证账户/credential/session注册事务、到期与撤销、并发用户名冲突；复验现有CLI/MCP、通知隐私和三层测试，不用测试替身证明密码、浏览器或数据库效果。
