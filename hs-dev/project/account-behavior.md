

<!-- hs-output:B2.O1:start -->
## 行为契约与统一业务模型

适用范围：metamemory 大众用户自助账号与Agent接入

### 谁在什么触发和前置条件下提供什么输入，得到什么结果？

访客在本地试用站点自助注册/登录，不再必须CLI创建Key。用户名3–32位ASCII字母数字/短横线并统一小写，口令15–128字符、不裁剪/改写；服务端生成全新稳定owner/空间，注册成功自动登录，不能由请求指定owner/tenant/role。本人直接保存三层记忆、管理联系人与画像；“我的Agent”签发具体委派Key，明文仅显示一次；敏感仍按原条目/Key/目的/版本/TTL授权。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

### 角色、对象、状态、不变量、权限及信息所有权如何一致解释？

账号、网页会话、Agent Key、后台job授权、operator分别建模。网页会话有服务端退出/闲置30min/绝对12h的可配置工程默认；Cookie秘密不进入JS或持久存储。当前/全部退出不删除记忆、不撤销Agent。已受理的普通整理继续，但依赖有限task/source/pipeline/owner/期限授权；不创建永久hidden Human Key，Agent提交不转换human权力。取消任务可撤销后续job效果，已保存原文保留。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

### 规则来源与当前代码相反时，如何分别记录应然与实然并避免固化缺陷？

应然大众自助进入，实然当前仅Key接入；新方案不把现状当产品决定。本人owner管理权不等于平台operator，operator仅显式本机管理操作赋予，不因首位注册、用户名或旧admin推导。新账号不按同名认领旧CLI空间。未核验身份标签保留，公开画像开关/受众、跨owner隔离和Agent原有可提交原文/候选意图行为保持真实，不贴只读标签。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

### 达成判据

- 输入、前后置条件和副作用可逐场景判断。：supported；输入、前后置条件和副作用可逐场景判断。 角色与异常副作用已逐场景给出；业务原话与工程默认分开，计划未被写成已实现。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review
- 同一术语和共享规则没有未解决冲突。：supported；同一术语和共享规则没有未解决冲突。 角色与异常副作用已逐场景给出；业务原话与工程默认分开，计划未被写成已实现。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, account-behavior-contract, account-decisions-and-challenges, account-proposal, account-receipt-review

证据与结论边界：仅本地账号行为设计；无真实身份核验、找回承诺、旧数据关联或公网发布；实现和容量验证另行执行。

<!-- hs-output:B2.O1:end -->
