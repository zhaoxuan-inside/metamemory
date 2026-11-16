# 本地账号数据与组件契约（待实现）

既有ApiKeyStore/credential_owners是凭证与委托根；新增schema采用现有资源加载约定，不修改已应用DDL。口令/令牌绝不进入记忆、任务、错误正文、审计或模型。

- accounts：随机account_id、唯一username_canonical、稳定随机tenant/domain/owner_actor、salt/hash及scheme/参数、status、password_version、created_at。口令不trim、Unicode不改写，长度15–128字符。
- credential_types：credential_id FK api_keys，kind=api/browser/task。类型标记不可由HTTP选择，不能仅删除标记把私有凭证变成公开API凭证。旧未标记CLI Key按原API凭证处理，不自动赋operator。
- browser_sessions：credential_id/account_id、csrf、创建/last_seen/idle/absolute期限、password_version、revoked_at。注销改状态，非批量清理旧业务数据。
- auth_challenges：随机Cookie哈希、CSRF校验材料、TTL5min、used状态。login/register前消费；后续API mutation使用session CSRF。
- auth_rate_buckets/auth_kdf_slots：共享DB的来源/用户名哈希桶和两席KDF租约；只有验证的前台请求更新session idle，后台不续会话。
- task_authorizations：task_id/credential_id/origin_credential_id/receipt_id、owner与原principal_kind、source_id/revision/full SHA256、params/config摘要、pipeline name/version/graph摘要、actions、password_version、expires_at/status。单来源仅本地NLP；HTTP/通用查询/模型/cache拒绝task凭证；原Agent不human提升。
- platform_operators：显式CLI授权的credential_id，API/注册不能创建。platform operator也不获得他人敏感/实际记忆读取通道。

KeyStore需区分public API认证、Cookie认证和只供worker的task凭证解析；活account/session验证贯穿SQL/模型/cache/SSE，而非仅middleware。产品JobAuthorization验证内存与持久化输入、源全文/版本、pipeline图，worker节点入口及NLP事务提交前回调；跨旧记忆的关联/模型任务不因本源receipt自动获准。

注册/登录/改密KDF在DB写事务外，KDF预算通过共享租约先获取，finally按租约owner释放，不让旧持有者释放新租约；账号和凭证/会话短事务原子。submit幂等旧id要回撤新建job身份，旧receipt不续期。取消锁顺序与提交前验证保持一致；terminal任务不可被授权失败处理改回运行。
