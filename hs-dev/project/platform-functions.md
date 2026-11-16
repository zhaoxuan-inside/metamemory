> 现行补充：三层记忆、本人归属、用户开启画像和公开/联系人受众以[memory-layers.md](memory-layers.md)为准；本文此前实际记忆直接分享和同tenant共享的描述属于已被覆盖的旧切片。联系人关系与其他未冲突规则继续有效。当前接口见[layer-api.md](layer-api.md)。



<!-- hs-output:B1.O1:start -->
## 功能基线与来源

适用范围：metamemory 产品意图与首版范围澄清

### 每项功能帮助哪个角色完成什么业务目的，稳定标识和来源是什么？

功能分母与来源：以下为根据用户愿景推导的设计基线，不是逐项用户确认或已实现声明。
- MM-ID 主体与身份：个人、组织、Agent注册、身份凭据、代理授权、账号退出；服务信息归属与可信连接。来源user-answers、user-request。
- MM-MEM 记忆：采集/手动记录、导入、来源锚定、事件与记录时间、版本、修订、冲突、删除与导出；服务长期上下文。来源user-request。
- MM-REL 关系：关注、双向连接、群组、共同记忆、关系撤销、屏蔽与异议；区分被提及的人与确认关系的人。来源user-request、user-answers。
- MM-FLOW 信息流通：私有/定向/公开发布、发现搜索、订阅、追问回复、共享与用途许可、撤回、派生来源关联。来源user-answers与公司信息示例。
- MM-CTX Agent上下文：按身份、目的与任务检索、预算选取、引用、冲突与不确定表达、纠错反馈、工具调用授权。来源user-request。
- MM-OPP 机会：需求与供给声明、授权分析、合作候选、可解释匹配、联系请求与拒绝；不将被提及者自动转为销售线索。来源user-answers；最后一项是待审设计约束。
- MM-TRADE 价值交换：信息服务/合作/交易意向、协商、履约证据、取消、争议、费用与结算接口。来源用户淘宝定位；具体交易类型和责任待定。
- MM-GOV 治理：权限、审计、投诉申诉、反冒名、滥用处置、保留策略、账号恢复、数据退出、运维与服务状态。为上述能力的派生支撑设计。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction

### 功能当前为纳入、排除、待定还是新增建议，边界如何区分？

八域纳入产品设计范围；具体社交推荐、身份认证强度、支付结算、聚合洞察商业规则保持待定。既有记忆内核可复用程度需测试，不能据README宣称已交付八域。自动第三人触达、实际付费和生产发布不在当前本地执行授权内。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction

### 原始需求未出现在功能台账时，怎样保留分母并定位遗漏？

原始要求映射：所有人记忆→MM-ID/MEM/GOV；人与人链接→MM-REL/FLOW；Agent上下文→MM-CTX；挖掘商机→MM-OPP/TRADE；百度腾讯淘宝定位→FLOW/REL/TRADE；上市公司例子→组织主体+信息来源+加工。未设计项保留标识与待定状态，不能静默删除。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction

### 达成判据

- 每项纳入功能可追到有效来源。：supported；八域各有原始诉求或派生支撑理由，未称用户逐项确认。；依据时点：current；依据：user-answers, scope-correction
- 重复功能合并后来源与范围仍保留。：supported；记忆流通与Agent消费共享来源和授权机制，分别保留目的与要求映射。；依据时点：current；依据：user-answers, scope-correction

证据与结论边界：本产物是有来源的功能设计基线，不代表八域功能已实现、用户价值验证或生产验收。具体高影响规则保持待定。

<!-- hs-output:B1.O1:end -->
