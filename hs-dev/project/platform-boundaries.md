

<!-- hs-output:B2.O2:start -->
## 异常、边界与设计期关联

适用范围：metamemory 产品意图与首版范围澄清

### 拒绝、重复、取消、中断和部分失败后哪些效果已发生，允许下一步是什么？

邀请拒绝后保持revoked，不自动发新邀请；重复接受accepted幂等；无关第三者访问返回不可见。分享前未接受、意图为候选/过期/非本人或用途非法时拒绝且不留授权。分享重复请求不新增有效重复授权；单条撤权后可重新明确共享。终止关系时同事务撤销本关系创建的授权，其他独立许可保持不变。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

### 行为关联哪些功能、用例和实现位置，尚未存在的对象如何标记为计划？

功能对应：MM-REL计划新增关系服务与认证REST入口；MM-FLOW复用manage_authz并建立关系授权映射；MM-CTX计划修复/v1/context传递scope/purpose；现有protocol/intents.py与domain/repository.py为已读取入口。新服务、接口和用例当前为计划，不是运行证据。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

### 重复、取消或部分失败已经产生效果时，剩余状态与允许下一步是什么？

部分失败：关系写入、授权写入或审计失败必须回滚，不出现关系已终止但本关系许可仍有效。并发分享与撤回使用同一关系锁顺序，提交后新查询看不到撤回授权。检索与返回间的许可变化依赖已有返回前复核，新增真实边界测试确认；已导出内容不可追回。

状态：supported；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

### 达成判据

- 异常不是笼统“报错重试”，已发生副作用有明确语义。：supported；异常不是笼统“报错重试”，已发生副作用有明确语义。 在明确的首片范围内给出可观察规则，计划、现状与未决已分开；不对待定商业行为作通过结论。；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption
- 计划引用没有冒充已经实现或执行。：supported；计划引用没有冒充已经实现或执行。 在明确的首片范围内给出可观察规则，计划、现状与未决已分开；不对待定商业行为作通过结论。；依据时点：current；依据：user-request, user-answers, scope-correction, development-resumption

证据与结论边界：首片行为契约与八域共同约束；组织认证、共同记忆争议、商业聚合、支付责任仍待决定，不声称全平台行为或实现完整。

<!-- hs-output:B2.O2:end -->
