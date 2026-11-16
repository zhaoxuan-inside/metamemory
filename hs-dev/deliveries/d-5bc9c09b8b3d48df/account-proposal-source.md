# MetaMemory 本地账户自助接入方案（调查稿，未实现、未获业务确认）

本轮仅只读检查当前源代码与主来源；写入仅限此暂存目录。不是生产安全认证，也不把注册登录当成邮箱、现实身份或联系人的核验。

## 首个可交付闭环

匿名访客以用户名/口令注册，服务端生成全新 opaque account/tenant/domain/actor，登录后管理本人三层记忆；网页会话有限期并能注销；自行签发、列出与撤销本人 Agent Key。Agent 默认可读本人 factual（界面称“实际”），sensitive 仍需具体凭证/目的/条目/期限专项许可，对他人仍仅已启用且符合受众条件的 profile。

不提供邮箱找回、实名标记、自动绑定旧 CLI 身份、全平台管理权限。口令丢失的恢复能力是明确未提供的产品局限，不能用知道用户名或一个 CLI Key 越权重置账户。

## 已观察到的现状与必须修改的缝隙

- ApiKeyStore 已保存 key 哈希、credential_owners，并将 human/admin 视为本人的管理者。role=admin 不是全平台 operator，不能继续混用。
- API `_identity` 和 `_headers` 目前只接受 Bearer/X-API-Key；限流 middleware 在路由前拒绝匿名请求。新 register/login 必须精确列为匿名入口，并在 KDF 前走专门限流；其余 API 不放宽。
- Console.request 只转发 Authorization，仅返回 status/body/content-type；丢失 Cookie、Set-Cookie 与 CSRF 头。不能仅加登录表单就宣称已支持安全会话。
- 当前 `/v1/identity` 返回原始内部身份（含 credential_id）；网页登录只需私有 account/actor 联系地址和能力列表，不返回 session credential_id 或 session token。公开 profile 不展示登录用户名或 account_id。
- `/v1/keys` 目前允许本人生成 Human 或 Agent Key。网页自助入口只准 Agent（服务端固定 role/principal_kind/owner，不能由 body 改 actor/owner/tenant），保留 CLI Key 认证兼容；秘密仅签发时显示一次，列出只显示标识/说明/时间。
- `/v1/metrics`、`/v1/audit/verify` 是全服务数据，现只要求 `_is_admin`。新账户成为本人 admin 后会因此取得全局观察能力。必须改独立 `_is_operator`，operator 仅显式本机管理操作授予，绝不能首位注册者自动获取。维护 `/v1/tasks`、全局配置/导出也逐项归类；本人记忆管理继续 owner-admin。
- Worker 的 context_factory 在单任务 try 外。当前失效 credential 抛错会跳出整批任务循环，并跳过 periodic，导致队首坏任务反复阻塞其他人及回调。注册会话过期前必须修复：单任务捕获授权失效、持久标记 failed/AUTH_EXPIRED 或专门 blocked，继续其余任务和 periodic。不能靠全局默认human兜底。

## 数据契约（建议，SQLite/PostgreSQL各有增量迁移）

| 对象 | 最低字段/约束 |
|---|---|
| accounts | account_id PK（随机）；username_canonical UNIQUE；username_display；tenant_id/domain_id/owner_actor（各由服务端随机生成，唯一映射）；password_scheme；salt；password_hash；kdf_params；status active/disabled；password_version；created_at |
| account_credentials | credential_id FK api_keys ON DELETE CASCADE PK；account_id FK；kind browser_session/agent；不自动纳管已有CLI key |
| browser_sessions | credential_id FK PK；account_id FK；created_at/last_seen_at/idle_expires_at/absolute_expires_at/revoked_at；csrf_hash；password_version |
| platform_operators | credential_id FK PK，或受管配置中的显式credential allowlist；只由本机管理员授予，不因role=admin推导 |
| authentication_attempts | purpose；HMAC化主体/IP桶；窗口起止/次数/短暂backoff；不保存口令、用户名原文或token |

复用现有 api_keys/credential_owners 作为权限层的credential登记。浏览器会话有独立生命周期记录，其凭证秘密只在HttpOnly Cookie内传输，不在响应JSON、URL或JS变量中返回。注册先做KDF，再短事务原子建立account/tenant和唯一身份；并发重复用户名只允许一个事务成功。不要持有数据库写锁执行昂贵KDF。

所有认证路径统一 active_credential 查询：api_keys存在 + 若为网页登录则session未撤销、idle/absolute未到期 + account active/password_version相符。CLI与Agent Key仍按其独立生命周期，不能误用网页登录的过期规则。

这个判断也必须用于access.layer_predicate/raw_predicate、ScopedInference/PolicyCallCache、worker重验和SSE。只改middleware或按需清理api_keys不够：旧Context可能仍能通过“api_keys存在”继续读或出站。session last_seen仅由经认证的人类网页请求更新，后台worker不续网页idle时长。

## 口令处理

当前运行环境实际只读确认 cryptography=50.0.2 且 Scrypt 可导入；项目声明下限是cryptography>=41。建议首版使用已声明依赖中长期可用的 Scrypt，保存scheme+参数以便以后升级，不另装库。候选参数 n=2**17,r=8,p=1，salt为每口令独立随机16B，派生32B，用Scrypt.verify验证；不以SHA256/API-Key哈希或AES加密代替口令KDF。参数依据[OWASP口令存储](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)，API依据[cryptography 50文档](https://cryptography.io/en/50.0.0/hazmat/primitives/key-derivation-functions/#scrypt)。

OWASP优先Argon2id；若选择它应显式提高项目cryptography最低版本并验证后端支持，而不是仅凭此机器50.x就向>=41所有安装承诺。不得在运行时失败后静默降成弱算法。

口令长度候选15–128字符、UTF-8最多1024B（产品限制建议，不声称为全部规范必填）；允许空格/Unicode，输入不trim/不截断、不写日志。用户名可先限制ASCII小写3–32字符，canonical规则固定；公共昵称与登录名分开，避免Unicode同形名及隐式账号合并。

KDF前执行共享数据库限流（按remote IP、HMAC用户名双桶）；不存在账号同样执行受限dummy KDF并返回统一401，避免快速失败枚举。KDF放受限线程池，不阻塞event loop；按部署内存设并发上限（候选2，每次约128MiB，须真实环境校准），满载返回429/503，不降低参数。跨API进程的限流/并发预算要共享；不能只靠每进程信号量就宣称全平台内存受控。代理X-Forwarded-For仅接受明确受信代理；默认按socket peer。

## 网页会话与CSRF

建议生产Cookie：`__Host-mm_session=<opaque random 32B token>`，Secure,HttpOnly,SameSite=Strict,Path=/，不设Domain；只在HTTPS生产开启注册登录。localhost试用必须显式开发模式、不同cookie名，清楚标示非公网生产配置。Cookie令牌服务端仅落SHA256，认证时常量时比较适用值，登录成功必轮换，注销删除相应api_keys行并记录session撤销（按选定FK保留审计策略）。

默认期限建议idle=30min、absolute=12h，属待校准产品默认；服务器时间判定，浏览器倒计时仅提示。每次登录建新随机会话，不接收客户端提供session ID；修改口令注销该账户其他网页会话。Agent Key不因单次网页注销自动吊销，用户可独立撤销；“注销所有会话/凭证”须分别明确操作结果。

Cookie凭证不进入localStorage/sessionStorage/IndexedDB；CSRF令牌可由同源GET /v1/auth/session取到并仅留内存，mutation要求X-CSRF-Token，且严格校验Origin/受信同源。login/register也需Origin+JSON/custom-header约束及限流，避免登录CSRF。不要把SameSite当完整CSRF防护。[OWASP会话管理](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)支持Cookie与服务端到期措施；具体期限是本方案建议。

API若同时收到Cookie与Bearer，身份不一致则拒绝（推荐最小实现直接拒绝双凭证）；不得静默选择更高权限身份。Bearer CLI/Agent API不要求网页CSRF，但不能用浏览器Cookie伪装Bearer来绕过。

## 接口草案

| 入口 | 行为/最小响应 |
|---|---|
| POST /v1/auth/register | username/password；忽略/拒绝tenant/actor/role/owner等额外身份字段；成功创建账户，是否自动登录需统一决定 |
| POST /v1/auth/login | 同上；成功Set-Cookie，JSON只给私有用户展示数据、expiry与内存CSRF，不给token |
| GET /v1/auth/session | 当前私有账户展示、能力和expiry，no-store；匿名统一401 |
| POST /v1/auth/logout | CSRF校验，撤销当前会话并清Cookie；不删记忆，不默默吊销Agent Key |
| POST /v1/keys | 人类owner网页会话；固定Agent类型/owner，随机新agent actor，Key只返回一次；note可指定；L1–L5与三层正交 |
| GET /v1/keys / DELETE /v1/keys/{id} | 仅当前owner的长期Agent Key，不展示/删除其他owner或网页登录session凭证 |

新Agent默认权限应表达为 factual，不是把visibility_ceiling设L2就声称三层生效。可保留L5 ceiling作为“能看到其专项获准的所有visibility”；或保守L2但必须解释授予L3 sensitive仍会受原ceiling阻断，不能有“已授权却读不到”的无解释行为。专项敏感授权仍走现有layer_sensitive_grant/revoke，不在创建Key时一键全开。

## Console与同源部署

最小选择：继续固定上游的Console代理，增加精确auth白名单路由与Cookie/CSRF请求头转发、Set-Cookie响应头透传。当前Console代理把HTTP方法由有无body推断，未来DELETE Key要明确method白名单；不得做通用任意URL代理。禁上游重定向，避免Cookie被转发给不同主机；浏览器auth与应用API均在同一origin，关闭跨域带cookie的泛CORS。

较干净的后续选择是FastAPI同源托管用户页面，但本轮不是授权改部署方式。UI当前token变量只存在内存，换成HttpOnly session后清除token表单为主流程，保留“高级：CLI Key接入”须明确与网页登录切换；注销epoch机制保留，清空旧账户DOM与未完成请求。Agent Key一次显示可复制，但不得持久化。

## 后台任务与会话期满

首版保守选择：网页提交的任务绑定该次session credential；会话到期/注销即停止后续受保护步骤，来源已经成功保存则显示“已保存，处理因登录失效未完成”，允许重新登录后显式重试。不能把成功保存说成整个流程失败丢数据；不能自动给用户生成不可见的永久Human Key让任务继续。

worker每节点进入、模型/缓存访问和结果提交前重验active_credential；已开始外部请求无法收回，要诚实记录该局限。SSE每poll重验并终止；worker不续人类idle时间。为公平性，失效任务状态需持久退出待执行队列，不让一个任务挡住所有账户。

若未来需要跨网页登录持续运行，另设计task-scoped capability：来源集合/分类/目的/TTL/动作固定、owner明确、可撤销，不提升敏感权利；这不是首版默认功能。

## 仍待产品确定

- 注册是否自动登录、账号恢复缺失如何展示、是否接受无恢复方式的试用范围。
- 部署是HTTPS同源公网还是localhost试用；Cookie安全配置不能猜。
- username和公开display name的初始规则；首版不支持改用户名时应说明。
- session默认期限、同账号同时会话上限、口令变更是否连同Agent Key撤销。
- 候选scrypt参数的实际P95/内存压测预算；本轮未运行口令KDF或容量实验。
