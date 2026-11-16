

<!-- hs-output:G1.O1:start -->
## 实际实现与同步的现行资料

适用范围：metamemory 公开信息的默认用途规则

### 当前切片实际改变了哪些代码、资源和可观察行为？

已实现敏感/实际/画像三层与独立owner归属；自己的Agent默认读实际，敏感许可按条目、Key、用途、版本和期限生效；他人只能读开启且受众允许的画像。SQL召回前过滤、直接/历史/grep/任务/SSE/Console出口及模型/缓存均收紧；新旧Webhook对外仅发状态，历史消息投递时在内存净化并重签名，原本地记录保留。普通界面保存走真实原文摄取与NLP Worker，生成event而不是intent；画像草稿、用户开关、公开/联系人受众、敏感授权撤回均可操作。

状态：supported；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final

### 哪些权威规则、配置或使用说明需随变更同步，哪些兼容行为必须保留？

现行产品方案在memory-layers.md，工程机制在layer-implementation.md，接口在layer-api.md，使用入口在social-guide.md；旧直接共享实际与同tenant共享规则已明确被覆盖。新增SQLite/PostgreSQL结构，不改旧DDL、不自动认领或分类真实旧数据；保留旧授权历史但禁止越层。已有本人Human的合法add/search/context和客户端行为经回归保留。

状态：supported；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final

### 新增代码看似成功却没有真实副作用或依赖Mock时，哪个要求仍未实现？

使用真实数据库、HTTP、Worker、MCP SDK、Chrome和wheel构建，没有以模型成功替身补能力。当前交付为可本地试用的记忆网络切片：测试通过不证明模型效果、商业成效或全平台生产就绪。三项真实网关测试未配置，公开注册、企业认证、共同记忆、商业匹配与交易仍未交付。

状态：supported；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final

### 达成判据

- 要求的业务路径有真实实现而非TODO或假成功。：supported；要求的业务路径有真实实现而非TODO或假成功。 本轮采用真实数据面与固定版本检查，用户决定、实现、失败和未完成能力分别可定位；未把本地试用写成全平台完成。；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final
- 没有扩大范围或覆盖其他工作。：supported；没有扩大范围或覆盖其他工作。 本轮采用真实数据面与固定版本检查，用户决定、实现、失败和未完成能力分别可定位；未把本地试用写成全平台完成。；依据时点：current；依据：layer-decision, profile-presentation-decision, development-resumption, layer-runtime-final, layer-operations-final, layer-http-final, layer-ui-final, layer-storage-final, layer-webhook-final, layer-review-final

证据与结论边界：本地受控试用；三项真实网关验证未配置，完整大众平台与商业交易尚未交付，没有真实旧数据迁移、公开部署或push。

<!-- hs-output:G1.O1:end -->
