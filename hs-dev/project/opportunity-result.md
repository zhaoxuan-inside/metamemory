

<!-- hs-output:G1.O1:start -->
## 实际实现与同步的现行资料

适用范围：metamemory 用户自选画像的机会发现

### 当前切片实际改变了哪些代码、资源和可观察行为？

已实现可操作的供需闭环：本人先发布画像，预览当前内容与联系地址，另行确认offer/need、1/7/30天（默认7），才参加发现。未选择的普通公开画像不参与。查找者可直接输入临时关键词和自身方向，不必先公开需求；对向、可见且独立参与的他人画像形成候选，返回实际文字重合与未经核验标签。详情重新判断，只有本人点击邀请才调用已有联系人流程，待对方接受。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

### 哪些权威规则、配置或使用说明需随变更同步，哪些兼容行为必须保留？

服务、双增量schema、API、代理、网页和Chrome脚本均有真实改动。元数据有独立CAS和绑定画像revision，关闭无记录也写revision1/nullkind墓碑；拒绝旧enable覆盖关闭。当前来源/画像/受众/关系/账号/Key活性及到期在SQL先过滤再排序/LIMIT，排除同owner，返回前重读版本/内容；地址只在专门许可有效的投影。机会设置仅本人human-admin，Agent保留原原文/候选权限并可查询机会，不能代本人启用。普通画像与既有邀请不因关闭机会而被改写。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

### 新增代码看似成功却没有真实副作用或依赖Mock时，哪个要求仍未实现？

正式发现使用真实本地SQL与ASCII词/中文二字的文字包含，最多12词/20结果，不做任意语言转写、语义理解、资质核验或收益预测；不调用外部模型，不用私有原文补词，不复用会审计query的旧search。query只在请求内，错误也不回显。只有启用/关闭的版本化摘要进入同事务审计，无query、正文或私有来源信息。使用见social-guide.md，产品方案与本文件实际结果分开。验收分母为原255+18=273项及原24+新11=35组Chrome，原3项模型未配置skip仍不计通过；最终结果由最后Skill run/commit绑定当前源。

状态：supported；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

### 达成判据

- 要求的业务路径有真实实现而非TODO或假成功。：supported；要求的业务路径有真实实现而非TODO或假成功。 有真实路径、独立反例与有标记的针对性结果，最后完整run为同版本提交条件；未完成商业/公网能力仍明确保留。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review
- 没有扩大范围或覆盖其他工作。：supported；没有扩大范围或覆盖其他工作。 有真实路径、独立反例与有标记的针对性结果，最后完整run为同版本提交条件；未完成商业/公网能力仍明确保留。；依据时点：current；依据：account-resumption, opportunity-current-behavior, opportunity-current-boundaries, opportunity-components, opportunity-service-current, opportunity-tests-current, opportunity-ui-current, opportunity-implementation-review

证据与结论边界：本机供需线索原型；字词不是已核实需求/收益；3项真实网关未配置skip保留，未部署公网或完成商业交易。

<!-- hs-output:G1.O1:end -->
