# 账号组件实施合同（实施选择，非用户确认）

现行产品/运行契约在 hs-dev/project/account-{behavior,boundaries,runtime,failures,api,data}.md。接口路径与JSON以account-api.md为准，保留POST /v1/keys原响应key并可追加key_id等字段。

## 核心与框架分工

- framework.security.accounts.AccountAuth(db,keys,config) 提供真正KDF、challenge、账号、session、退出/改密、共享限流/KDF预算。
- framework.security.keys.ApiKeyStore 继续持有secret哈希/角色/归属；增加 credential_kind=api/browser/task 与 entropy_bytes=32的受信创建选择；HTTP永远不能选择私有类型。公开authenticate/require_identity默认拒绝browser/task；内部identity_by_id(id,purpose='browser'|'task')只解析对应类型。默认api兼容旧Key。
- framework.security.credential_policy：credential_live_sql(key_alias='live',allow_task=False) -> (SQL,args)，无DB读写，当前时间入参或内部time；验证account/session/基本task元数据，默认任务拒绝。owner_live_sql(tenant_col,domain_col,owner_col)检查来源账户未停用，legacy无账户保持原有权限；无永久hidden-human或system兜底。
- protocol.jobs.JobAuthorization：产品来源/params/config/graph摘要与本源NLP的权威校验；框架只调用hook，不反向import业务。
- Root负责app.py/bootstrap.py、jobs/access/facade、节点/写事务hook与worker；另一个角色负责网页/proxy/浏览器；独立角色负责真实HTTP/SQLite/PG测试。

## AccountAuth对接方法（dict仅下列cookie_value为服务器私有，不进JSON）

- issue_challenge(remote:str) -> {cookie_value,csrf_token,expires_at}
- register(username,password,challenge_cookie,csrf_token,remote,old_cookie='') -> SessionResult
- login(同上参数) -> SessionResult
- resolve_session(cookie_value,touch=True) -> identity|None，identity不含Cookie/CSRF秘密
- session_payload(cookie_value,touch=True) -> SessionResult|None
- check_csrf(identity,csrf_token) -> bool
- logout(cookie_value,csrf_token,all_sessions=False) -> {logged_out:True,sessions_revoked:int}；无活session只清Cookie
- change_password(cookie_value,csrf_token,current_password,new_password,revoke_agents:bool) -> {changed:True,requires_login:True,agents_revoked:int}
- SessionResult={cookie_value(仅register/login),user:{username},identity,csrf_token,idle_expires_at,absolute_expires_at}。identity含既有tenant/domain/actor/owner_actor/role/principal_kind/visibility_ceiling/credential_id，并追加credential_kind='browser',account_id,password_version；不含明文token/密码。HTTP响应去掉cookie_value及identity中的credential_id。
- AccountError(code,message,status=400,retry_after=None)，错误固定短句，不含输入秘密。register/login挑战消费+速率限制在KDF前；用户名规范见产品契约。成功新建session时撤销同浏览器old_cookie（不影响别的设备、Agent或job）。
- ApiKeyStore.grant_operator(key_id) / is_operator(key_id)：只显式受信本机操作，需活的api类型human/admin；任何注册或API不能授予。CLI --create-key --operator由Root接线。

AuthConfig先提供mode='local'|'disabled'、session_idle_seconds=1800、session_absolute_seconds=43200、challenge_seconds=300、task_seconds=43200、kdf_parallelism=2、kdf_lease_seconds=60及认证速率的可校验默认。本轮只本机受控模式；不发明公网身份/恢复承诺。local请求需loopback，代理也检查原socket peer，不因其上游loopback就放公网。

KDF固定v1=Scrypt n2**17,r8,p1,salt16B/output32B；只在请求时运行，不在AccountAuth构造器做昂贵dummy派生。未知用户名也做一次受共享预算约束的等量KDF，并始终失败；不提供假的验证成功。保存scheme/参数。共享DB预算两席，租约owner安全释放，跨实例配置不一致应fail-closed，不能每进程各算两席。

## 新增SQL类型/来源字段（两个后端；旧DDL不改）

accounts与credential_types/browser_sessions/auth_challenges/auth_rate_buckets/auth_kdf_slots/platform_operators见account-data.md。

task_authorizations精确字段：receipt_id PK, task_id UNIQUE FK tasks(id), credential_id UNIQUE FK api_keys(key_hash), origin_credential_id TEXT, origin_kind TEXT, tenant_id, domain_id, owner_actor, principal_kind, source_id, source_revision INTEGER, source_digest TEXT, params_digest TEXT, config_digest TEXT, pipeline_name TEXT, pipeline_version INTEGER, pipeline_digest TEXT, actions TEXT(JSON), password_version INTEGER nullable, account_id nullable, expires_at REAL/DOUBLE PRECISION, status active/revoked。origin引用留作历史，不因网页logout级联删除；task private类型标记必须保留，不能只删标记把它变API Key。Root产品模块写/核验此表，框架live helper只检查元数据活性与origin Key仍存在、account/password版本、task非terminal、TTL；源全文/图/实际输入必须由产品hook另验。

Root first scope仅为已认证human browser提交普通记忆创建receipt，固定本源NLP；不把Agent API请求转为Human receipt。Agent原有Key/写入/候选行为保留，敏感读取仍需原授权。task credential不返回客户端、不出Key列表、HTTP/通用ReadScope/grep/模型/cache都拒绝。网页foreground也采用本地NLP/本地检索，模型功能保留原高级Key通道，不声称真实模型已验证。

Root hook在GraphExecutor每节点及数据库fenced写事务入口校验receipt，校验与NLP/实体等写入同事务；锁顺序task→receipt→origin/account→source。NLP从已验证源重建/核验真实输入，所有segment和entry_id必须属于该source；本源job禁跨旧记忆关键词关联。submit预置tsk_uuid，任务/typed key/receipt同事务；幂等旧id撤回本次新建job，旧receipt不续期。
