# 机会发现：最小安全架构独立挑战（调查建议，未实现/未获用户确认）

只消费已准许当前访问者读取、且用户另外明确选择用于机会展示的profile。本文没有把机会发现解释成授权读取actual/sensitive，也不把关键词匹配称为商机已证实或收益保证。

## 最小闭环

本人从当前有效profile创建一张供给/需求卡片：手写简述、方向supply/demand、少量手选能力/需求标签、关联本人profile及revision。界面明确预览其他人实际可见文本，另行启用机会展示。本人按一张自己的有效卡片发起匹配，系统只在当前身份可读的、已启用的互补方向卡片中做确定性标签交集，返回引用和解释。没有共同标签则无结果，不编造“潜在意向”。撤回、来源变化、联系人断开后后续搜索和详情立即不返回。

本阶段不自动联系、不代替双方确认、不估算收入、不向新主体发送通知；高级Agent可执行受限读取，不可自行启用/修改/发布卡片。是否允许Agent为主人发起匹配，须作为明确产品决定；即使允许也只能用同一profile策略，不能去真实记忆补全缺失标签。

## 架构建议

### 数据契约

`opportunity_cards`：card_id、owner tenant/domain/actor、profile_id FK、profile_revision、kind supply/demand、summary、tags(JSON)、state draft/enabled/withdrawn、revision、created/updated、可选expires_at。

- 卡片属于profile的独立授权用途，不能把profile已公开当机会展示同意；默认draft。
- 初版不增加独立受众配置，动态继承当前profile的public/contacts范围，减少两套权限冲突；不能因为卡片开关比profile更宽而扩大受众。
- summary/tags是用户新的公开/联系人投影。若允许文本不同于profile正文，须明确这是需本人预览确认的独立披露，依然绑定profile有效性；不能假称它自动获得全部原始记忆引用权。
- 来源只绑定本人可管理的profile。其私有来源引用保持在owner的管理界面，对他人只显示profile可公开标识；禁止把source_ids、原文锚点或敏感说明放进解释。
- enabled必须expected_revision，修改summary/tags/kind后回draft或要求重新明确启用；旧确认不得自动发布新文本。

### 权限入口

建议单独产品协议动作：卡片list/create/update/set_enabled、match、detail，确切命名待产品合同固定，不复用现有普通记忆的publish或share来偷偷新增用途。

- 写入：活的Human owner-admin、当前profile归属与可读、profile有效，浏览器CSRF适用；Agent/reader不能启用或修改。
- 列表/搜索/详情：新 `opportunity_scope(context,tenant)` 复用current profile ReadScope的tenant/domain/owner/账户状态/受众/联系人关系/来源revision/withdrawn/stale/credential活性。还必须cards.enabled、profile revision对应、卡片TTL未过期。
- 使用purpose=opportunity-discovery（建议名），不得将本功能默认声明成search以绕过独立用途开关。现profile发布purpose如只有search/agent-context，需要显式产品扩展，不能让模型“凑个允许值”。
- 当前JobAuthorization只授权单source的本地NLP，不能拿它做跨人匹配。首片同步、短请求、只读匹配，避免无声扩大receipt；后续异步必须另订窄授权合同。

### 匹配执行

先按SQL权限收缩候选，再匹配：调用者自己的enabled请求卡 + 互补kind + 至少一个规范化tag精确相等；本机确定性算法，不读取私有记忆、不调用模型、不预计算全体用户关系图。返回card/profile公开ID、手写summary、共同tag、两侧对应文本/标签版本与“候选，需本人核实”的说明。

排序使用公开可解释信号（共同tag数量、稳定ID等），不使用隐藏画像、敏感性、信贷处境、支付能力或推断的个人弱点。命中计数也在可读候选内计算，避免统计隐私侧信道。分页使用稳定排序和服务端上限，不从全库top-k后过滤造成空页/排名泄漏。

优先不落匹配结果表、不建pair缓存。每次match和detail实时读取政策；前端收藏若今后引入，只保存双ID，展示前重新裁决，不保存对方卡片正文副本。接口返回前复核双方当前卡片/profile revision与受众，拒绝正在被撤回的旧结果；已经展示或被用户复制的内容无法收回，界面不得声称撤回会抹掉他人的记忆。

## 具体最小反例

1. profile已经公开，但用户没点机会展示：卡片不能进入匹配，也不能被Agent通过普通search结果视为本用途授权。
2. profile只对联系人可见，机会卡开关打开：未建立关系者及其Agent仍不可见；断开关系后详情也统一404。
3. 用户把actual记忆里“朋友乙离职经济紧张”写成卡片：系统不能把乙当成真实供给/需求主体或向贷款商推荐。首片卡片主体固定本人、仅本人手写自述；涉及第三方的文本无法靠关键词准确识别所有情况，须明确披露禁止代替第三方表示意向并由本人确认，不能声称自动内容分类已解决。
4. 请求A卡与候选B卡匹配后，B撤回profile：缓存、旧cursor、匹配详情都不得继续展示B卡；不能只从新搜索移除。
5. 用户先启用卡，再修改summary为更敏感内容：修改回draft或新的expected_revision确认，不能沿用旧enabled开关自动发布。
6. Agent请求把kind写supply但在正文加入“帮我联系所有人”：数据不会变成执行指令；接口无外联动作，Webhook继续只进度字段。
7. 卡片绑定的profile来源被纠正、删除或升敏感：复用profile有效性判断，卡片同时退出；不能因卡片独立文字仍在就继续用旧来源“背书”。
8. 卡片文本和profile受众不一致：不以“用户本人创建”为理由公开到更广范围。

## 最关键未决（影响实现，不替负责人默认）

- 首个机会任务究竟是本人寻找合作、找服务/找客户，还是全平台需求洞察？本方案仅支持前者候选查找，不能替代平台商业数据授权。
- 卡片summary是否必须等于/节选profile正文？若允许新文本，需独立预览/启用；来源引用应标为“相关本人画像”，不能自动证明供需真实。
- 标签是用户自选自由标签还是有限词表？首版建议自由标签但限制长度/数量、保留原文并做明确大小写/空格规范；中文同义词不自动判等，少召回优于伪造理解。
- 机会有效期与供给可用性：是否必填截止日？不应把长期画像当长期有交易意愿。
- Agent能否发起match、查看主人私有管理卡？即使有这个入口，也必须独立裁决而非默认全能。
- 展示本人或同owner卡是否有价值；是否排除本人结果；是否要求双方都能看见对方卡才返回？无外联首片可单向本人可见，但不能暗示对方已看过或愿意联系。

## 最小验证

真实SQLite/PG及真实HTTP：profile默认关闭机会用途、explicit enable、draft/withdrawn/stale/source修订、public/contacts/关系撤回、不同owner/Agent/reader写入拒绝、disabled account与撤销credential、手工标签确定性依据、旧cursor/详情拒绝、修改需重新启用。断言说明不含source私有IDs/锚点/原文，不产生消息/通知/模型调用/额外receipt授权。未取得实际用户效果证据前，只称候选匹配功能，不称已挖掘真实商机。

## 对协调者缩小方案的复核

协调者候选为：仅引用现有已发布profile，不写独立公开summary；metadata包含offer/need/collaborate、active、consent_revision，默认关闭，本人预览现有profile及opaque联系地址后启用。读侧复用eligible_entries，再绑定active与profile revision，本地词语交集排序、排除本人、不记录query、不自动联系。

这个切片能少维护一份公开正文，建议采用。但必须补下列边界：

- **机会开关自己的CAS版本**：metadata另有revision，启用/关闭均按expected_revision更新。仅绑定profile的consent_revision不够：profile不改时，延迟的旧enable请求能在用户关闭后重新开启。失败返回冲突，客户端重新获取本人当前状态，不能自动重试启用。
- **本人判定**：排除结果按tenant/domain/owner_actor与principal.owner_actor，不按Agent.actor；Agent名字不同但仍代表主人，不应把本人画像当他人机会。
- **显式发布条件**：除了eligible_entries，还要求memory_layer=profile、profile_state=published、来源有效、active及consent_revision=当前policy_revision。eligible的本人私有分支不能作为draft/withdrawn画像的发布证明。账户停用、凭证撤销和contacts关系变化仍走原live策略。
- **地址投影单独受控**：mm://tenant/domain/owner_actor仍是可跨场景关联的稳定地址，即使opaque也不是匿名。只在明确机会同意且当前可见的结果中生成；普通external_view、profile搜索、关闭后的详情不增加地址。页面预览地址+文本+受众，改受众/改profile使旧机会同意失效。不能把operator或源引用当地址授权。
- **撤回竞态**：服务端选结果后，在最终投影地址前复验metadata revision、profile revision/状态和关系。最好在同一读取事务内形成响应快照；不用长期缓存结果。已返回到其他浏览器的内容无法收回，这与后续请求即时拒绝要分开说明。
- **query不持久化的实义**：POST body承载，Console不得转成GET ?q；不进audit.query、task params、metrics标签、错误回显、事件payload或浏览器持久存储。普通access日志只路径/状态。不调用现有记录query的通道再声称本功能不记录。
- **方向矩阵固定**：offer/need互补；collaborate与何种方向匹配必须由产品明确成表。不能按关键词推断对方愿意交易或已授权联系；解释仅称共同词语，并保留完整profile可见上下文，尤其“暂不提供X”不能被展示成“提供X”。
- **排序不受不可见候选影响**：权限、opportunity active、受众和本人排除先于LIMIT/计数/排名；排序只依赖当前可见profile公开内容，稳定tie-break用opaque ID。别先全库取top-k再过滤。算法若有候选扫描上限，诚实声明是有限候选发现，不声称全体最佳匹配。
- **限额**：query字符数/词项数、单页limit、每人启用数、HTTP请求频率与数据库查询预算均有服务端上限。可选首版query<=256字符、词项<=12、limit<=20、每profile一条metadata（UNIQUE）；这些数值是实施候选，不是已验证容量。keyword归一规则明确，不把任意用户regex/SQL表达式当查询。
- **分页与缓存**：首版无全局pair/正文缓存；cursor不包含query或profile正文，不能跨身份重用，详情仍复验。若不做详情和分页，首版一次有限结果更易保证；不能把浏览器旧卡片当作可联系授权凭据。

最有价值的反例测试是“先发enable请求、随后关闭、旧enable最后到达”，以及“先得到contacts候选、关系撤销后用旧profile_id请求详情/地址”。它们分别验证撤回是否被延迟写覆盖、地址是否成为普通profile读取的新旁路。
