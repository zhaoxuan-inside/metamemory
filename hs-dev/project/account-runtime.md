

<!-- hs-output:E4.O1:start -->
## 运行顺序与资源边界

适用范围：metamemory 大众用户自助账号与Agent接入

### 谁拥有状态和资源，开始、提交、可见和释放分别发生在何时？

AccountAuth持有账号、挑战、session、口令与共享KDF预算；ApiKeyStore持有高熵凭证和不可由客户端覆盖的类型；产品JobAuthorization持有task/source/input/config/pipeline/owner/版本/TTL绑定。owner-admin只管理本人，platform_operators仅本机显式授权。服务端生成owner，现有CLI身份不按用户名纳管。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 线程、进程、事务或异步任务边界怎样影响顺序？

先做Origin/挑战/限流，再占共享KDF预算并在事务外计算哈希，最后短事务原子建立账号/归属/session。SQL提交与Cookie送达是两个边界；送达失败可登录核对，不能重复建主体。网页NLP受理事务预置tsk_uuid、typed job credential及receipt ID，submit保存固定params，再插receipt；submit若命中旧id须撤回本次未使用凭证并复用旧receipt，不续期。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 资源释放或结果可见发生在不同边界时，成功和结束分别如何判断？

网页登录退出只撤销session；job仅本源本地NLP，用户可独立取消。每节点入口和NLP提交前验证receipt，提交检查与写入同事务并锁task/receipt/source策略行；输入由已验证源重建且核对存储/运行params与config摘要、pipeline摘要。task凭证HTTP/一般查询/模型/cache全拒绝，Agent来源不转换human。原文先存；取消后已存原文与已完成条目保留。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 达成判据

- 关键副作用顺序与所有者可判断。：supported；关键副作用顺序与所有者可判断。 顺序、资源、已提交效果与剩余边界已分清；实验、静态推演与待实现用例分别标明。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline
- 单操作原子性未被外推为跨资源原子性。：supported；单操作原子性未被外推为跨资源原子性。 顺序、资源、已提交效果与剩余边界已分清；实验、静态推演与待实现用例分别标明。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

证据与结论边界：账号/session/receipt尚未实现；本阶段仅运行机制准备与既有KDF探针，不宣称业务验收。

<!-- hs-output:E4.O1:end -->
