

<!-- hs-output:B2.O1:start -->
## 行为契约与统一业务模型

适用范围：metamemory 用户自选画像的机会发现

### 谁在什么触发和前置条件下提供什么输入，得到什么结果？

本人发布并开启画像后，可选择“我可提供/我在寻找”，预览此画像及实际联系地址，单独确认参与机会发现；默认关闭，选择1/7/30天，默认7天。不另新增公开summary/tags，展示内容就是当前已开启画像。查找者输入临时query与自己的方向，不必发布自己的需求；本人寻找匹配对方提供，本人提供匹配对方寻找。本地仅按可见画像的文字交集生成线索，结果不是双方确认、身份核验或收益保证。

状态：supported；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

### 角色、对象、状态、不变量、权限及信息所有权如何一致解释？

管理只能由画像的活人类owner-admin完成，Agent仅可查询与打开当前可见候选。机会metadata与画像分开，绑定profile revision并有独立CAS revision，停用机会不改变普通画像，也不取消已有邀请。关闭/到期、画像停用或变更、来源失效、账号停用、受众或联系人变化，后续匹配与详情立即重新裁决；同owner按tenant/domain/owner_actor排除自己，不能用Agent.actor绕过。地址只在明确机会用途生效的投影出现。

状态：supported；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

### 规则来源与当前代码相反时，如何分别记录应然与实然并避免固化缺陷？

应然来自大众链接与商机愿景、三层外露上限及画像用户开关；实然已有普通检索会审计query，尚无独立机会许可，不能仅复用search改purpose。offer/need、默认7天、文字交集和限量结果是本地工程选择，未称用户逐项确认。合作可写入提供或寻找画像；独立合作规则、收藏/反馈、自动引荐与交易保留未来，不因首片省略认定不需要。

状态：supported；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

### 达成判据

- 输入、前后置条件和副作用可逐场景判断。：supported；输入、前后置条件和副作用可逐场景判断。 用户决定与工程提案分开；真实独立反例已处置，待实现/待外部决定范围保持可见。；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review
- 同一术语和共享规则没有未解决冲突。：supported；同一术语和共享规则没有未解决冲突。 用户决定与工程提案分开；真实独立反例已处置，待实现/待外部决定范围保持可见。；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

证据与结论边界：仅本地产品行为契约；无机会功能实现或匹配效果验收，不代表商业数据许可或交易授权。

<!-- hs-output:B2.O1:end -->
