

<!-- hs-output:E4.O3:start -->
## 故障场景推演或实验

适用范围：metamemory 私人保存与忽略线索

### 在哪些关键副作用前后检查了失败，观察到什么残留状态？

真实独立产品/工程/验证复核，修正失效仍可清除、区分200活/2000总、保留空clear墓碑、Agent不受偏好过滤、无targetFK和返回前重验。全为本地工程选择，不伪称用户访谈或同意更多商业利用；无需新增提问才能实现当前可逆功能。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 实际实验和静态推演分别证明到哪里，未验证条件是什么？

运行合同FollowupService(composition)：list(identity,state,after,limit)、get(identity,profile_id)、update(identity,body)；固定REST /v1/opportunities/followups静态路径先于/{profile_id}，复用现OpportunityError与_fixed validation，schema双后端增量。Root接线，独立角色实现/测试，单写者managed apply。所有静态推演与即将实施的测试分开。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 故障检查本身失败或状态不明时，怎样查明残留效果再决定重放？

需真实双后端/HTTP/Chrome：本人跨session、他人/Agent隔离、保存只引用、失效/删除/结束关系/账号/Key/画像回撤、私人偏好不改变Agent、分页/配额/CAS墓碑、无通知自动联系、无query或对方正文落跟进表。当前无真正外部阻断；验收后仍保留企业核验/官方信息/交易的长期分母。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 达成判据

- 随机等待和偶然重跑没有代替因果验证。：supported；随机等待和偶然重跑没有代替因果验证。 有实际定位与独立反例，方案和待实现范围分开，副作用/退出/权限可判断。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance
- 不可逆与未执行部分保持可见。：supported；不可逆与未执行部分保持可见。 有实际定位与独立反例，方案和待实现范围分开，副作用/退出/权限可判断。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

证据与结论边界：新跟进合同未实现或验证；不增加外部商业利用/自动触达/Agent偏好委派。

<!-- hs-output:E4.O3:end -->
