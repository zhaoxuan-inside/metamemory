> 现行补充：三层记忆、本人归属、用户开启画像和公开/联系人受众以[memory-layers.md](memory-layers.md)为准；本文此前实际记忆直接分享和同tenant共享的描述属于已被覆盖的旧切片。联系人关系与其他未冲突规则继续有效。当前接口见[layer-api.md](layer-api.md)。



<!-- hs-output:B2.O1:start -->
## 行为契约与统一业务模型

适用范围：metamemory 产品意图与首版范围澄清

### 谁在什么触发和前置条件下提供什么输入，得到什么结果？

共享业务模型：主体由认证身份定位，个人、组织与Agent各自保留代表权限。记录者、被提及者、发布者和消费者是不同角色。
MM-ID：现有Key作为本地身份，tenant代表工作区，domain代表数据域，actor代表操作者；组织认证与公开注册保持待定。
MM-REL：A给B邀请，pending时不共享；只有B可接受；accepted不自动产生内容许可；任一参与者可终止，第三者不可探知关系详情。重复邀请返回原记录，终止后不自动重开。
MM-MEM：记忆保留来源、时间、陈述者及版本；修订追加历史，冲突不能静默覆盖。首片复用本人明确声明的意图，candidate不能当成已确认需求。
MM-FLOW：关系和用途许可分别检查；仅分享指定对象，明确search或agent-context目的和可选到期时间；直接读取、检索及上下文均以当前许可为准。
MM-CTX：用户指定任务与用途，按权限选取当前有效内容并附引用；关系撤销、单条授权撤回或到期后，新请求不得返回旧内容。记忆是数据，不赋予执行工具的权限。
MM-OPP：由本人主动声明的需求和供给产生可解释候选；推断、联系请求及双方同意分开。第三人画像和聚合商业用途规则待定。
MM-TRADE：意向→约定→履约→完成/取消/争议；本地首片不实现付款或成交。交易类型、费用、责任和证据保留为后续明确决定。
MM-GOV：操作归属认证主体，管理与授权变更留痕；账号退出、共同记忆异议传播和公开内容屏蔽保持待定，不冒充已解决。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

### 角色、对象、状态、不变量、权限及信息所有权如何一致解释？

首片不变量：身份不取请求体自报actor；只有邀请接收方接受；关系不自动授予权限；本人意图分享校验tenant/domain/subject、active状态及有效期；用途不能扩张；关系撤回只撤销它创建的授权。相同tenant内的现有记忆可见性属于工作区语义，不能称每个actor的所有数据天然私有。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

### 规则来源与当前代码相反时，如何分别记录应然与实然并避免固化缺陷？

现状：已有Key、意图状态、授权、SQL过滤和真实TCP测试，缺联系人关系；context丢弃scope/purpose。应然：目的和范围必须到达授权过滤，关系-授权操作保持原子。不得用已有实现限制反改用户定位，也不把新增API写成已交付。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

### 达成判据

- 输入、前后置条件和副作用可逐场景判断。：supported；输入、前后置条件和副作用可逐场景判断。 在明确的首片范围内给出可观察规则，计划、现状与未决已分开；不对待定商业行为作通过结论。；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption
- 同一术语和共享规则没有未解决冲突。：supported；同一术语和共享规则没有未解决冲突。 在明确的首片范围内给出可观察规则，计划、现状与未决已分开；不对待定商业行为作通过结论。；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

证据与结论边界：首片行为契约与八域共同约束；组织认证、共同记忆争议、商业聚合、支付责任仍待决定，不声称全平台行为或实现完整。

<!-- hs-output:B2.O1:end -->
