# 后台授权方案独立复核（B2调查稿，未实现、未获用户确认）

关联交付由协调者提供：d-5bc9c09b8b3d48df。这里只比较两个提案；不以本建议代替产品决定。

## 推荐

优先有限 task-scoped receipt。它比每账号永久 hidden Human Key 多一项授权对象和核验逻辑，但能明确回答“哪项已受理任务、为了谁、对哪些来源、在什么期限内可以继续”。网页登录的注销与任务取消分别有清楚语义，不需要泛用system或隐藏永久Human权限。

永久账户internal-human凭证并非因为它不展示就天然不安全；最小问题是它仍表达整位Human的所有权，权限宽且无自然结束点。若后续后台任一代码路径漏掉来源约束，账号下未授权给该任务的敏感记忆也能被它读取。Key秘密未保存不能阻止服务端通过已保存credential_id重建Human上下文，当前worker正是按credential_id查身份；因此“HTTP不能用hash登录”解决的是外部认证，不是后台最小权限。

## 最小反例

| 情形 | 永久internal-human的弱点 | 有限receipt必须如何拒绝 |
|---|---|---|
| 用户只上传一份普通文档，后台流程按tenant扫描全部记忆 | 永久Human身份能读同owner全部sensitive；一处漏过滤即可进入摘要/NLI/日志 | 仅允许receipt绑定episode及其派生条目；其他episode即使同owner也不在授权内 |
| 受理后任务params或pipeline发生变化，复用旧身份继续 | 永久身份不表达原任务范围 | receipt绑定task_id、pipeline名称+版本/图摘要、输入/来源摘要；不匹配拒绝，不从可变params反推新授权 |
| 原Agent仅有actual权限，提交任务后网页注销 | 若统一转换internal-human，会把Agent提升成Human | Agent任务继续使用原真实Agent credential与专项敏感授权；不能转换成Human receipt |
| 源actual改为sensitive或发生纠正/删除，任务仍持旧normalized文本 | 永久owner能继续读，旧prompt也仍存在 | 执行前重验当前层、源版本/摘要和存活状态；旧快照不能代替源授权；升敏感阻断旧actual处理 |
| 用户注销网页，但明确未取消任务 | session已删除不应悄悄制造另一个永久身份 | receipt本身独立、有限且只维持已受理范围；UI说明注销不等于取消已受理任务 |
| 账户停用、修改口令、receipt过期/取消 | 永久key若只查api_keys存在会继续 | 所有本地读/写、模型/缓存出站以及worker均查询同一实时receipt/account策略，不依赖清理器 |
| 一项受理任务重试或重复请求 | 为每次重试新建凭证会无限续期、造成孤儿授权 | 按已存在task_id幂等复用原receipt，不自动延长expires_at；必须显式重新授权才可建立新范围 |

额外反例：receipt限定单episode后，现有organize的跨旧记忆NLI和consolidate扫描不能默认运行。若为了“保持效果”把receipt放宽为同owner所有factual，又把来源范围变大了。首片使用本源处理；确需跨来源比较时，受理时明确固定额外来源集合和版本，或另开有依据的后续授权活动，不能在worker中自动扩权。

## 最少必要实现合同

1. **独立授权记录**：job_id/credential_id、task_id UNIQUE、owner account/tenant/domain/actor、source_episode、source内容/权限revision、pipeline名称+版本/图摘要、输入摘要、allowed_actions、created_at/expires_at、status active/revoked/completed、password_version。初始12h是待决定产品默认，不是外部规范或用户已接受值。
2. **精确签发时机**：human网页accept_add完成身份/CSRF/源校验后，在同一事务内保存source、创建task并签发receipt。重复source/task只复用原授权，不续期。幂等失败、任务失败入队则整笔不留下孤儿receipt。Agent入口不走该签发分支。
3. **凭证类型不可混淆**：可复用api_keys随机内部credential行与新的job元数据，但必须显式标识credential_kind=task（与principal_kind正交，或新增明确job principal）。HTTP `require_identity` 必须硬拒绝task kind，即使得到它的原始随机秘密也不能登录；列表/普通key发行入口不可创建、读取或转换此类型。不能依靠“目前没有人知道秘密”作为拒绝机制。
4. **worker只信服务端receipt**：根据task_id读取receipt，重建受限身份并复核固定对象；不把params._identity的human/admin标志当授权。receipt credential的owner/kind/task关联不匹配即拒绝。处理完成原子终结receipt，取消撤销；自动重试不得延寿。
5. **统一live predicate**：account active/password_version相符、receipt active未到期、task/source/pipeline/输入摘要匹配、当前来源存在且层级兼容。进入节点、本地对象读取、模型/缓存命中与出站、结果提交前均核验；SQL范围限定receipt来源及授权派生对象。API Key已有撤销逻辑仍约束Agent原调用。不要仅认证API或只查api_keys存在。
6. **状态公平性**：context_factory授权失败在单task隔离处理，并持久标记AUTH_EXPIRED/AUTH_REVOKED/SOURCE_POLICY_CHANGED等有限状态，继续其他任务和periodic。用户可以看到“原文已保存，后续处理因权限变化停止”，不能假称原文丢失或默默重试热循环。
7. **撤销与在途边界**：logout仅撤销当前web session；cancel task撤销receipt；停用账户终止其所有任务能力；密码版本变化是否撤销已受理任务须明确（提案包含password_version则默认撤销）。已经发出去的外部请求不能收回，只能在返回后拒绝进一步提交/对外展示；不要声称撤销具有时间倒流效果。

如果单机性能或工程复杂性使每节点查询过重，可以复用事务内短期快照，但不能跨节点或外部请求边界缓存授权，也不能把session注销当作后台receipt永久有效的理由。

## operator与旧CLI身份

独立operator表或显式配置allowlist；仅本机CLI显式operator flag/管理动作授权。新注册owner-admin不是operator，首位注册者也不是。无account映射的legacy CLI Key仅保留原认证与本人记忆能力，不得自动升级operator。全局metrics/audit.verify/全平台维护单独operator核验；本人三层管理继续owner权限。

## CSRF与proxy补充

先提供匿名pre-login challenge：随机短期nonce放HttpOnly/host-only preauth cookie，配对CSRF值由同源响应返回仅留内存；register/login须同时匹配cookie与X-CSRF-Token并核验Origin，成功或过期使challenge失效并轮换正式session。仅用Origin或要求JSON不能替代完整设计；也不因是登录前请求就无条件放行。

Console固定上游代理明确保留Cookie、X-CSRF-Token、Origin与多条Set-Cookie头，不能把多Set-Cookie合并成一个逗号字符串。禁止跨主机重定向转发凭证；请求method明确白名单。真实HTTPS生产用Secure/HttpOnly/SameSite、host-only cookie；localhost开发模式须显式分开。Bearer+Cookie双身份冲突拒绝。

## 下一步最小证明

- Human单episode receipt不能读同owner其他sensitive/actual，不能执行被改pipeline或新增source；account停用、源升敏感、receipt取消/过期均在模型/cache/local读取阶段拒绝。
- 同一个Agent请求不会得到Human receipt；撤销原Agent Key后后台停止。
- 注销网页不阻断已明确受理且有效的receipt任务；取消任务则停止；重试不延长receipt，任务context_factory失败不阻塞其他账户。
- task credential无论原始secret或hash都不能经HTTP/Bearer/Cookie登录，不出现在正常列表；注册者不能访问operator入口。
- 真实浏览器/代理测试预登录CSRF、正式session轮换、两条Set-Cookie透传、跨Origin拒绝、注销和过期；不把服务端单元测试冒称浏览器验收。

两案都需要active account/session与operator边界；真正新增的差异是receipt对象及其task/source范围。为省这个对象而采用永久hidden-human，会把权限证明分散在每个任务调用点，长期审计成本更高。因此建议选择有限receipt，并把跨源NLI等暂时超出receipt的能力诚实列为未启用。
