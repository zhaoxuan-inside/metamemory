> 现行补充：三层记忆、本人归属、用户开启画像和公开/联系人受众以[memory-layers.md](memory-layers.md)为准；本文此前实际记忆直接分享和同tenant共享的描述属于已被覆盖的旧切片。联系人关系与其他未冲突规则继续有效。当前接口见[layer-api.md](layer-api.md)。

# 联系人与定向共享：本地首片接口契约

## 身份与权限
复用Bearer API Key的tenant/domain/actor，忽略请求体自报的执行者。tenant是共享工作区，不是自然人；跨个人演练使用独立tenant。组织核验、注册和委派尚未实现。admin可变更联系人和共享，reader/agent不能代理同意或共享。新关系参与者由完整三元组定位。地址段暂限字母、数字、点、横线、下划线，避免旧授权地址分隔符歧义。

## 接口
- POST /v1/relationships：target={tenant_id,domain_id,actor}，返回pending关系。重复邀请返回同一记录，不自动接受或重开已撤销关系。
- GET /v1/relationships：仅当前身份参与的关系；limit=1..100，after为游标。
- POST /v1/relationships/{id}/respond：decision=accept|revoke。仅接收方接受；任一参与方可撤销，无关身份404。
- POST /v1/relationships/{id}/shares：memory_id、purposes=[search,agent-context]的非空子集、ttl_seconds=1..2592000（默认86400）。须accepted、本人tenant/domain/subject匹配、declared且active的意图、L2/L3/L3D可见性、未过期。重复生效授权不延长权限；改期限先撤回再分享。
- POST /v1/relationships/{id}/shares/{memory_id}/withdraw：仅撤回调用方在该关系生成的授权，不修改他人或独立授权。
- POST /v1/search：scope=self|network|public及明确purpose；关系成立不代表可搜索。
- POST /v1/context：传递scope，仅允许agent-context用途（默认该值）；非该用途400，类型非法仍由真实协议拒绝。普通search许可不能经该入口冒充Agent许可。

## 一致性
关系-共享同锁顺序；变更与审计同事务；撤销关系只撤销其关联授权。授权写入、映射或审计失败整体回滚。共享许可绑定接收方数据域，检索SQL及返回裁决都校验。意图被更新时撤回其联系人共享，需要重新明确分享；授权期限不超过意图期限。独立旧授权遵循原有契约，不被联系人撤回误伤。

## 兼容与边界
原有内核保留同tenant工作区共享语义，因此本接口拒绝同tenant定向共享，不能把它说成actor私有隔离。联系人服务没有改变直接读取原文的旧权限；共享消费通过带目的的search/context。撤回后新请求失效，不承诺追回已导出内容，也不保证客户端无法自行将已读内容交给外部Agent。

本片无支付、第三方触达、模型调用、公开注册、重开已撤销关系、普通记忆评论和真实企业认证。上述功能继续保留在平台路线图，不作为已交付能力。PostgreSQL使用同一持久化接口，但本次新增路径的实际验收先以SQLite为准。

PostgreSQL使用独立DDL；分享与意图修改以同一intent锁顺序串行；来源超过Key可见性上限拒绝共享。新路径将用真实PostgreSQL补验，不能用SQLite并发结果代替。
