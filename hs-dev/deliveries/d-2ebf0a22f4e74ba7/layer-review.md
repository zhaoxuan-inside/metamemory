# 独立评审及处置记录

真实角色：product_challenge审查产品语义与UI，engineering_challenge审查凭证/API/后台与缓存，repair_evaluation实现独立真实集成测试。角色判断不是用户决定；三层和画像受众以原始用户快照为准。

已处置：同tenant不等于本人；旧实际共享不能越层；低ceiling来源不能用于画像；缓存命中需重验权限；模型需核验episode和全部record来源；NLI不得混入其他owner/敏感原子；条目升敏感需收紧原文；敏感auto摄取走真实NLP；普通记忆不能全部伪装成intent；版本冲突409；NDJSON测试解析与context命名遮盖已修。

真实Chrome先完成14组画像/权限操作，再扩展普通原文摄取与真实Worker状态；新增版本待最终受管检查。所有角色仅暂存镜像，源通过单一managed apply更新。Ruff曾写入产品缓存引发source drift，工具拒绝后保留cache与证据、rollback/replan，未直接编辑执行状态绕过。

诊断日志保留原失败。早期全套运行跨越一次恢复窗口、出现schema临时不存在，不作为同一版本验收；随后固定代码后通过受管分组统一检查。之前一次受管检查业务/构建通过但有一行lint失败，已修，仍需最终整组复验。实际模型的三项联网效果验证未配置，不用成功替身补齐。

补充实际发现及修复：最终出站复核定位Webhook把节点out整包外发的旁路，engineering_challenge暂存修补并通过3项真实HTTP测试；新事件只入状态，旧队列发送时内存净化并重签名，原存储payload/signature保留。内部Outbox/ProgressBus保留原事件；OTel只读确认无content/input/output/error正文出站。此发现说明此前238项通过并非权限完整性的证明，新增测试后按241项重新验证。

修复复验：新增真实HTTP测试Receiver的空log_message覆盖被源审计拒绝，已移除并沿用标准HTTP日志实现；按当前产品根目录修正导入排序。随后实际运行获授权的同一quality命令，exit=0，输出：

```text
{
  "python_files": 128,
  "findings": [],
  "ok": true
}
All checks passed!

```
