

<!-- hs-output:B2.O3:start -->
## 规则取舍与回答后反例复核

适用范围：metamemory 私人保存与忽略线索

### 规则冲突有哪些后果、候选与建议，谁作出决定？

真实独立产品/工程/验证复核，修正失效仍可清除、区分200活/2000总、保留空clear墓碑、Agent不受偏好过滤、无targetFK和返回前重验。全为本地工程选择，不伪称用户访谈或同意更多商业利用；无需新增提问才能实现当前可逆功能。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 回答能否处理历史、交接或边界反例，哪些功能需要同步？

运行合同FollowupService(composition)：list(identity,state,after,limit)、get(identity,profile_id)、update(identity,body)；固定REST /v1/opportunities/followups静态路径先于/{profile_id}，复用现OpportunityError与_fixed validation，schema双后端增量。Root接线，独立角色实现/测试，单写者managed apply。所有静态推演与即将实施的测试分开。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 负责人回答后出现历史或权限变化反例时，原决定是否足以处理，需同步哪些功能？

需真实双后端/HTTP/Chrome：本人跨session、他人/Agent隔离、保存只引用、失效/删除/结束关系/账号/Key/画像回撤、私人偏好不改变Agent、分页/配额/CAS墓碑、无通知自动联系、无query或对方正文落跟进表。当前无真正外部阻断；验收后仍保留企业核验/官方信息/交易的长期分母。

状态：supported；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

### 达成判据

- 角色共识没有代替负责人决定。：supported；角色共识没有代替负责人决定。 有实际定位与独立反例，方案和待实现范围分开，副作用/退出/权限可判断。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance
- 未决取舍仅阻断依赖范围，受影响功能同步。：supported；未决取舍仅阻断依赖范围，受影响功能同步。 有实际定位与独立反例，方案和待实现范围分开，副作用/退出/权限可判断。；依据时点：current；依据：account-resumption, layer-decision, profile-presentation-decision, followup-contract, followup-product-review, followup-engineering-review, followup-acceptance

证据与结论边界：新跟进合同未实现或验证；不增加外部商业利用/自动触达/Agent偏好委派。

<!-- hs-output:B2.O3:end -->
