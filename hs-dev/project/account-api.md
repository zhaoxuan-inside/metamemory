# 本地账号HTTP契约（待实现）

所有网页登录与应用请求同源；代理显式method、固定上游，转发Cookie/Origin/CSRF并透传全部Set-Cookie，禁止重定向泄密。Cookie是HttpOnly/SameSite=Strict/Path=/的高熵秘密，只落哈希；CSRF值可留JS内存。当前注册/登录仅本机受控试用，不开放公网。

| 方法与路径 | 输入/前提 | 结果 |
|---|---|---|
| GET /v1/auth/challenge | 匿名；来源限流 | csrf_token/expires_at及HttpOnly预登录Cookie |
| POST /v1/auth/register | username/password，挑战Cookie+X-CSRF-Token+Origin检查 | 新稳定空间并自动网页登录；Set-Cookie；SessionPayload |
| POST /v1/auth/login | 同上 | 新随机session；SessionPayload |
| GET /v1/auth/session | 仅活网页Cookie | SessionPayload，no-store；秘密不在JSON |
| POST /v1/auth/logout | 当前session的CSRF；无活session可只清过期Cookie | logged_out=true；只退出当前网页 |
| POST /v1/auth/logout-all | 本人Cookie+CSRF | 全网页退出，Agent/job保持独立 |
| POST /v1/auth/password | current_password/new_password/revoke_agents(bool必须明确) | changed/requires_login/agents_revoked，终止旧网页和旧human job |
| POST /v1/keys | 本人网页仅Agent；note及visibility_ceiling，role必须agent | key明文仅一次、key_id、note；固定owner和随机agent actor |
| GET /v1/keys | 本人 | 只公开API凭证；隐藏session/job；网页登录列表为Agent |
| DELETE /v1/keys/{key_id} | 本人Cookie+CSRF，只能本人的公开Agent Key | revoked=true |
| POST /v1/tasks/{task_id}/cancel | 本人人类或该task原始Agent Key，CSRF适用 | canceled；不删除原文/已完成条目 |

SessionPayload={user:{username},identity:{tenant_id,domain_id,actor,role,principal_kind,owner_actor,visibility_ceiling},csrf_token,idle_expires_at,absolute_expires_at}；不得返回Session秘密或job秘密。Cookie与Bearer同时存在拒绝，不静默挑选身份。高级API Key模式及原/v1/identity保留，不能靠Key换用户名密码账号/会话。

新账号不自动得到operator。/v1/metrics、/v1/audit/verify使用显式operator判定；role=admin只表示本人资源管理。Agent可读实际并提交原文/候选，不可签发凭证/修改密码/开启画像/授权敏感；敏感条目仍须专项许可。
