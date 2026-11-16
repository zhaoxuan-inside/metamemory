

<!-- hs-output:G1.O1:start -->
## 实际实现与同步的现行资料

适用范围：metamemory 大众用户自助账号与Agent接入

### 当前切片实际改变了哪些代码、资源和可观察行为？

本地大众入口已实现：默认用户名密码注册/登录、同名规范与稳定随机空间、HttpOnly Cookie、挑战/CSRF/Origin、闲置/绝对期限、退出本机或全部网页、改密及明确撤销Agent选择。我的Agent可签发一次性明文展示、列出与撤销；保留高级API Key接入。旧CLI空间不按同名认领，operator只由本机显式授予，普通admin不能看全服务metrics/audit.verify。使用路径见social-guide.md。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

### 哪些权威规则、配置或使用说明需随变更同步，哪些兼容行为必须保留？

三层与画像受众继续由用户决定：本人Agent默认实际，敏感逐项许可，外部仅用户开启的画像。账号活性贯穿SQL/模型/cache/SSE；网页前台本地处理。受理网页记忆签发有限本源NLP receipt，绑定owner/account/password版本、task/source revision+全文SHA256、输入/config/graph摘要与期限；HTTP和一般查询不接受task凭证。退出不取消已受理整理，取消/改密/停用/来源修改使后续处理失效；原文和已完成条目保留。实际context配置和节点输入参与核验，实体归一与跨旧记忆关键词被跳过。新事务持行锁复验，事务内嵌套仍查lease，提交/回滚清除授权缓存。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

### 新增代码看似成功却没有真实副作用或依赖Mock时，哪个要求仍未实现？

正式路径使用现有cryptography真实Scrypt（n2**17/r8/p1）、随机盐、共享DB两席KDF租约与速率桶，未模拟登录/模型成功。浏览器连接实际HTTP、Cookie、SQLite和Worker；相同账号反例使用真实PostgreSQL。验收范围保留原241项并新增14项=255项，另有原15+新9组真实Chrome；原3项真实模型网关未配置的skip保留，不算通过。最终通过与否以本交付当前锁内最后一次Skill run及commit绑定的源哈希为准。没有公网部署、恢复服务或生产容量承诺。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

### 达成判据

- 要求的业务路径有真实实现而非TODO或假成功。：supported；要求的业务路径有真实实现而非TODO或假成功。 有真实实现与有标记的诊断/复验，最终同版本检查作为提交闸门，长期未实现能力仍明确保留。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review
- 没有扩大范围或覆盖其他工作。：supported；没有扩大范围或覆盖其他工作。 有真实实现与有标记的诊断/复验，最终同版本检查作为提交闸门，长期未实现能力仍明确保留。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-component-contract, account-runtime-code, account-auth-code, account-contract-tests, account-implementation-review

证据与结论边界：本地可操作原型；真实网关3项仍未配置/跳过，不计通过；公网身份/恢复、生产容量与商机交易未完成。

<!-- hs-output:G1.O1:end -->
