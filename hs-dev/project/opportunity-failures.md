

<!-- hs-output:E4.O2:start -->
## 失败、重复与恢复规则

适用范围：metamemory 用户自选画像的机会发现

### 超时、取消、重试、竞争和中断后哪些效果可能已提交？

响应丢失可能写已提交：重新GETsettings核对独立revision，不盲目自动重复开启。当前画像/受众/来源修订使绑定失效，需重新预览确认，关闭不取消既有邀请。无候选不扩大检索私有层；结果有限说明当前规则/窗口，不保证全平台无供给。无权限/失效详情统一404不泄露存在性，配置非本人也同样隐藏。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

### 如何检测冲突、补偿或向前修复，终止条件和资源上限是什么？

query长度2..256、最多12字词、limit1..20，SQL范围先门禁后LIMIT，不扫描全store做Python权限过滤。不建全局缓存/游标，不写私有查询日志；元数据失败回滚，公开画像不被开关副作用更改。旧网页CSRF/Origin、Cookie/Key混用与实时身份底座沿用；任务私有类型硬拒绝。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

### 某个副作用已经提交后取消或重试，会保留、重复还是补偿什么？

数据库提交和HTTP送达分开，不声称跨资源原子。关系/来源/账号与发布切换在后续请求和返回前再验，不能承诺追回已看/复制内容。用户点击发邀请失败时不自动联系重试。并发关闭与旧enable用独立revision反例验证；先查询当前可见集合再选结果，计数/partial也不能包括未授权对象。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

### 达成判据

- 超时不等于未执行，取消不等于撤销。：supported；超时不等于未执行，取消不等于撤销。 已列角色、顺序、资源、副作用与失败处置，静态推演没有当已实现运行。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance
- 重复处理与恢复不破坏既定不变量。：supported；重复处理与恢复不破坏既定不变量。 已列角色、顺序、资源、副作用与失败处置，静态推演没有当已实现运行。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-engineering-review, opportunity-independent-acceptance

证据与结论边界：仅运行合同；机会服务/SQL/UI尚未实现，本轮不声称真实匹配质量或商业效果。

<!-- hs-output:E4.O2:end -->
