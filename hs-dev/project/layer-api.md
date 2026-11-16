# 三层记忆接口

现行行为见[产品方案](memory-layers.md)；本文件只描述实现契约。REST/MCP检索与context共用读取策略，context用途固定为agent-context。

POST /v1/protocol 接收 {"action":"动作","body":{...}}。身份只来自Bearer凭证；请求体不能覆盖owner、credential或principal类型。

| 动作 | body | 结果 |
|---|---|---|
| layer_list | limit 1..100、after | memories及next_cursor；仅本人可读条目 |
| layer_classify | memory_id、memory_layer=sensitive/factual、confirm=true | 当前条目及revision；仅本人人类 |
| layer_profile_create | content、source_ids（至多32） | 独立画像草稿、memory_id/revision |
| layer_profile_set | memory_id、enabled、audience=public/contacts、expected_revision | 当前状态与新revision；旧revision返回409 |
| layer_sensitive_grant | memory_id、key_id、purpose=search/agent-context、ttl_seconds=1..2592000 | authorization_id及到期时间 |
| layer_sensitive_revoke | authorization_id | revoked |

mutations仅owner的人类admin凭证可操作，且受凭证L1–L5上限约束。Agent权限绑定确切Key hash ID，普通联系人授权和同tenant不能替代委托。新建Agent Key通过本人/v1/keys创建，owner由服务端绑定。

新增原文event与intent_declare接受memory_layer=sensitive/factual，缺省敏感；不能在普通写入中自报profile。分类仅作用于当前条目，混合原文不会随其中一条改为实际；敏感条目的读取许可不开放整段原文grep。

旧social_share及manage_authz.grant不再签发原始记忆对外许可；旧授权历史保留，访问受新层级上限约束。画像启用与停用由独立接口完成，不能用manage_visibility绕过。

任务与SSE只返回状态，不返回原参数、原文、模型输出或错误正文；按owner与提交凭证限制。Console只返回本人统计和状态，原始复核队列暂不向客户端开放。旧无有效凭证任务不执行，需本人重新提交；定时任务需配置活credential_id，不能以scheduler身份继承所有人的记忆。

后台Webhook仅发送任务状态、任务ID及节点ID。历史待发送回调也在投递时净化并重新签名；本次未迁移或清理真实队列原文。内部任务记录继续保留，外部回调不携带记忆内容。
