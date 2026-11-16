

<!-- hs-output:E4.O2:start -->
## 失败、重复与恢复规则

适用范围：metamemory 大众用户自助账号与Agent接入

### 超时、取消、重试、竞争和中断后哪些效果可能已提交？

重复注册由唯一约束与事务保证一主体；并发改密用password_version冲突检测。认证失败不回显口令/令牌。退出失败清页面但不宣称服务端已失效。Agent签发响应丢失不重取秘密，先撤销再重建。job取消/来源修订/升敏感、账户停用、原Agent撤销与TTL在执行时重验，不把已受理或已存原文说成整个任务完成。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 如何检测冲突、补偿或向前修复，终止条件和资源上限是什么？

Scrypt采用实测n=2**17,r8,p1,salt16B/output32B；本机派生+verify0.505s、峰值RSS约151MiB，仅为环境探针。共享DB两席KDF预算与租约/释放，加来源及用户名双桶限流，满载拒绝而不降算法。worker单任务授权失效持久失败并继续其他任务/periodic；不靠默认system/human绕过。数据库和Cookie/HMAC外部投递不声称跨资源原子。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 某个副作用已经提交后取消或重试，会保留、重复还是补偿什么？

改密终止旧web session与旧版本human job，明确可选撤销Agent；退出全部web不撤销Agent或已经受理job。job重试不能延长TTL/更换输入/偷偷授权跨源。public/contacts画像仍按当前用户开启和受众读取；新账户非operator，平台指标与全局审计核验独立授权。新schema增量加载，既有DDL与真实旧空间保持原样。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 达成判据

- 超时不等于未执行，取消不等于撤销。：supported；超时不等于未执行，取消不等于撤销。 顺序、资源、已提交效果与剩余边界已分清；实验、静态推演与待实现用例分别标明。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline
- 重复处理与恢复不破坏既定不变量。：supported；重复处理与恢复不破坏既定不变量。 顺序、资源、已提交效果与剩余边界已分清；实验、静态推演与待实现用例分别标明。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

证据与结论边界：账号/session/receipt尚未实现；本阶段仅运行机制准备与既有KDF探针，不宣称业务验收。

<!-- hs-output:E4.O2:end -->
