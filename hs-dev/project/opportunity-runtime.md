

<!-- hs-output:E4.O1:start -->
## 运行顺序与资源边界

适用范围：metamemory 用户自选画像的机会发现

### 谁拥有状态和资源，开始、提交、可见和释放分别发生在何时？

OpportunityService持有设置、启用/关闭、发现和详情规则；Root适配/v1与/api，网页只是客户，不缓存另一套权限。opportunity_listings唯一profile_id，绑定owner、独立revision、当前profile_revision和expires_at；无记录即未启用。请求不携带可覆盖身份，活human-admin管理，Agent只读。地址只在独立用途有效且当前可读的Item中出现。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

### 线程、进程、事务或异步任务边界怎样影响顺序？

configure同memory-policy:<id>事务锁读取profile行/政策行/metadata，先验证owner/有效身份/CAS，再验证启用确认与profile_revision；每次写增独立revision，旧enable冲突409。discover用POST临时query+自己的方向，经完整ReadScope普通可读门禁和额外独立用途交集筛选；过滤/对向/自排除/文字交集全部早于LIMIT，稳定排序，limit+1标部分；返回前再验当前IDs。detail重跑同门禁，不接受旧结果授权。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

### 资源释放或结果可见发生在不同边界时，成功和结束分别如何判断？

本地文字交集是可解释线索，不调用模型、不读取私有来源补词、不用旧protocol_search保存query。固定counter可记录次数，日志/任务/记忆/审计/缓存不写query或匹配词。用户本人点击旧社交邀请接口才形成待接受关系；发现200本身无触达、成交或对方同意副作用。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

### 达成判据

- 关键副作用顺序与所有者可判断。：supported；关键副作用顺序与所有者可判断。 已列角色、顺序、资源、副作用与失败处置，静态推演没有当已实现运行。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance
- 单操作原子性未被外推为跨资源原子性。：supported；单操作原子性未被外推为跨资源原子性。 已列角色、顺序、资源、副作用与失败处置，静态推演没有当已实现运行。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

证据与结论边界：仅运行合同；机会服务/SQL/UI尚未实现，本轮不声称真实匹配质量或商业效果。

<!-- hs-output:E4.O1:end -->
