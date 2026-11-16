

<!-- hs-output:B2.O1:start -->
## 行为契约与统一业务模型

适用范围：metamemory 私人保存与忽略线索

### 谁在什么触发和前置条件下提供什么输入，得到什么结果？

本人human-admin在当前可见机会中主动保存或标不相关，私有跟进列表按saved/dismissed管理，可清除/恢复；状态绑定owner而非浏览器session，不复制他人正文、地址、画像版本内容或临时query，不通知发布者也不自动联系。Agent/reader/task不读写私人跟进状态；Agent原实际读取与提交能力不变。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 角色、对象、状态、不变量、权限及信息所有权如何一致解释？

对象为本人tenant/domain/owner/profile引用，saved/dismissed/cleared独立CAS；无rowrevision0，清除写revision1墓碑，旧enable/save不得覆盖。新save/dismiss请求检查时须当前可读机会，失效已有项只generic unavailable；清除始终可用，恢复需当前可见。对方删除不级联删除本人的CAS历史，target无FK。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 规则来源与当前代码相反时，如何分别记录应然与实然并避免固化缺陷？

跟进是本人界面偏好，不默认成为Agent记忆/公开画像；仅human发现SQL在LIMIT前排除dismissed，Agent查询不随偏好差异暴露。273项/35组底座已提交；本合同是新范围设计，尚未实现/运行验收，不用文档存在代替行为。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 达成判据

- 输入、前后置条件和副作用可逐场景判断。：supported；输入、前后置条件和副作用可逐场景判断。 有实际定位与独立反例，方案和待实现范围分开，副作用/退出/权限可判断。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance
- 同一术语和共享规则没有未解决冲突。：supported；同一术语和共享规则没有未解决冲突。 有实际定位与独立反例，方案和待实现范围分开，副作用/退出/权限可判断。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

证据与结论边界：新跟进合同未实现或验证；不增加外部商业利用/自动触达/Agent偏好委派。

<!-- hs-output:B2.O1:end -->
