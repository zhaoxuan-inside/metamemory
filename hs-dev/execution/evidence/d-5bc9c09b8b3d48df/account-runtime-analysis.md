

<!-- hs-output:E4.O3:start -->
## 故障场景推演或实验

适用范围：metamemory 大众用户自助账号与Agent接入

### 在哪些关键副作用前后检查了失败，观察到什么残留状态？

已静态推演：KDF前后、账号事务提交与Set-Cookie之间、受理submit与receipt之间、每节点/每次NLP提交、退出/取消/改密/Key撤销之间的失败窗口。真实实验仅是既有Scrypt派生/校验和上一交付真实SQL事务/HTTP底座；本阶段没有运行未实现的注册或Cookie操作。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 实际实验和静态推演分别证明到哪里，未验证条件是什么？

真实探针证明当前依赖能以候选参数派生并校验，给出本机耗时/RSS；不证明生产P95、并发预算正确或账号事务已实现。设计反例明确将由真实SQLite/PostgreSQL、HTTP CookieJar/Chrome、共享连接预算和可控存储拒绝测试验证；不用模型成功替身或随机等待证明权限。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 故障检查本身失败或状态不明时，怎样查明残留效果再决定重放？

未知或失败保持原日志与状态；真实数据不盲重放/迁移。未来账号响应超时先登录核对，job参数摘要/来源版本冲突就停止本job，不覆盖或给receipt续期。实现阶段用有效锁/前像恢复自有变更，同版检查过后再提交，不以设计文本或退出码代替行为验收。

状态：supported；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

### 达成判据

- 随机等待和偶然重跑没有代替因果验证。：supported；随机等待和偶然重跑没有代替因果验证。 顺序、资源、已提交效果与剩余边界已分清；实验、静态推演与待实现用例分别标明。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline
- 不可逆与未执行部分保持可见。：supported；不可逆与未执行部分保持可见。 顺序、资源、已提交效果与剩余边界已分清；实验、静态推演与待实现用例分别标明。；依据时点：current；依据：account-resumption, account-current-behavior, account-current-boundaries, account-receipt-review, account-proposal, account-kdf-baseline

证据与结论边界：账号/session/receipt尚未实现；本阶段仅运行机制准备与既有KDF探针，不宣称业务验收。

<!-- hs-output:E4.O3:end -->
