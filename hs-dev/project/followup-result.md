

<!-- hs-output:G1.O1:start -->
## 实际实现与同步的现行资料

适用范围：metamemory 私人保存与忽略线索

### 当前切片实际改变了哪些代码、资源和可观察行为？

已实现本人私人保存/不相关/清除与分页管理。机会卡可主动保存或忽略，跟进面板saved/dismissed按profile引用展示，打开详情实时验权；清除失效项不必先恢复对方画像。跨本人session/Key共享状态，同租户不同owner隔离，Agent/reader/task不读写这项私人UI状态。原三层记忆/Agent摄取/机会读取未改为只读；Agent发现不查询偏好表，不能从结果差异推断私有跟进。

状态：supported；依据时点：current；依据：account-resumption, followup-components, followup-service-current, followup-tests-current, followup-ui-current, followup-implementation-review

### 哪些权威规则、配置或使用说明需随变更同步，哪些兼容行为必须保留？

持久表仅tenant/domain/owner/profile_id/state/revision/updated_at，无正文、地址、query或对方信息快照，无targetFK。CAS墓碑防止旧save覆盖clear。每次读当前机会门禁；失效只通用不可用，稳定引用重新获准后可展示最新内容，旧dismissed持续作用直到本人清除/改saved。列表按本人引用分页，整页失效仍可next_cursor。200活/2000总配额同owner事务计算，先CAS再quota；已有更新/清除不被总量阻断。摘要审计只动作/引用/revision。使用见social-guide.md，产品与运行合同见followup-behavior.md/followup-runtime.md，精确接口见本交付followup-components-source.md（含最后稳定引用定案）。

状态：supported；依据时点：current；依据：account-resumption, followup-components, followup-service-current, followup-tests-current, followup-ui-current, followup-implementation-review

### 新增代码看似成功却没有真实副作用或依赖Mock时，哪个要求仍未实现？

正式路径依赖真实SQL、HTTP、Cookie/CSRF及实际Chrome，不使用模型/存储成功替身。独立角色写9新场景×2后端=18项，加原273项共291项，原3项真实网关未配置skip不计通过。原35+新增10组真实Chrome共45组，含11条引用分页期间发布方撤回首项后旧页泛化无正文地址。最终通过以本交付最后完整16命令、源未漂移及submit记录为准，本文不替代执行。

状态：supported；依据时点：current；依据：account-resumption, followup-components, followup-service-current, followup-tests-current, followup-ui-current, followup-implementation-review

### 达成判据

- 要求的业务路径有真实实现而非TODO或假成功。：supported；要求的业务路径有真实实现而非TODO或假成功。 实际路径/独立反例/同版提交闸门可定位，设计/实现/未完成区分，保留全部真实基线与网关skip。；依据时点：current；依据：account-resumption, followup-components, followup-service-current, followup-tests-current, followup-ui-current, followup-implementation-review
- 没有扩大范围或覆盖其他工作。：supported；没有扩大范围或覆盖其他工作。 实际路径/独立反例/同版提交闸门可定位，设计/实现/未完成区分，保留全部真实基线与网关skip。；依据时点：current；依据：account-resumption, followup-components, followup-service-current, followup-tests-current, followup-ui-current, followup-implementation-review

证据与结论边界：本机私人界面引用原型；不延长对方许可，不默认委派Agent，不代表公网/官方企业核验或交易完成。

<!-- hs-output:G1.O1:end -->
