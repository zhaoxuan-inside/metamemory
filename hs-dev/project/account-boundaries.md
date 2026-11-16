

<!-- hs-output:B2.O2:start -->
## 异常、边界与设计期关联

适用范围：metamemory 大众用户自助账号与Agent接入

### 拒绝、重复、取消、中断和部分失败后哪些效果已发生，允许下一步是什么？

同名并发注册只建一个主体；注册响应丢失不能断言未创建，改用登录核对。错误口令/未知账号统一失败且先限流。Cookie与Bearer混用拒绝、不静默升级。会话退出/过期后原context、缓存、SQL、模型和SSE不能继续对外读；退出网络失败立即清展示，但明确服务器退出未确认。Agent签发响应丢失明文不可重取，撤销该条后重建，不自动重复签发。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

### 行为关联哪些功能、用例和实现位置，尚未存在的对象如何标记为计划？

产品行为关联现有三层/Key/Worker/Console；账号与session/challenge/job receipt/operator表、认证路由、Cookie/CSRF代理和UI均为待实现定位。网页先采用本地NLP整理；job只操作本次已批准来源，跨旧记忆模型分析不因receipt自动获准。普通网页登录退出与Agent Key显式撤销区别：前者不取消已受理job，后者必须阻止该Agent后续步骤。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

### 重复、取消或部分失败已经产生效果时，剩余状态与允许下一步是什么？

改密需当前口令，终止所有旧网页会话并使旧密码版本的job失效；界面显式选择是否同时撤销Agent，默认勾选，不能宣传改密后所有程序访问自动安全。退出全部网页登录不删除记忆/画像。账号停用、任务取消、来源修订/升敏感和Agent撤销在执行时复核；失效任务持久退出待执行队列，不能挡住别人的任务和periodic。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

### 达成判据

- 异常不是笼统“报错重试”，已发生副作用有明确语义。：supported；异常不是笼统“报错重试”，已发生副作用有明确语义。 角色与异常副作用已逐场景给出；业务原话与工程默认分开，计划未被写成已实现。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review
- 计划引用没有冒充已经实现或执行。：supported；计划引用没有冒充已经实现或执行。 角色与异常副作用已逐场景给出；业务原话与工程默认分开，计划未被写成已实现。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

证据与结论边界：仅本地账号行为设计；无真实身份核验、找回承诺、旧数据关联或公网发布；实现和容量验证另行执行。

<!-- hs-output:B2.O2:end -->
