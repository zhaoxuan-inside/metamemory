# 私人线索跟进合同（工程提案）

动机：已实现发现与本人邀请，但没有稍后查看/不相关反馈。本片只实现本人私有界面状态，不改变三层记忆，不把它作为Agent默认实际记忆，更不把查询、跟进偏好加入公开画像。后续显式Agent委派读取偏好另行设计。

保存仅存引用；重新打开当前详情仍执行机会用途/来源/画像版本/期限/联系人/账号/Key门禁，不因保存延长许可。关闭已失效线索不删除别人的数据或已有邀请，无通知/自动触达。profile失效或删除，已保存引用显示通用“当前不可用”，不泄露原因、旧内容、地址或发布者身份；不能创建失效/猜测对象的新跟进状态。清除自己已有引用在对象不可用时也可进行。

状态saved|dismissed|cleared。cleared为CAS墓碑，不物理删除行；无行revision0，清除无行可写revision1（不验证外部存在与否，只本人私有空引用，不允许无限任意ID：valid mem_[a-f0-9]{32}，已核实store.next_id为uuid4.hex）。saved/dismissed新增或恢复需要当前可见的外部profile。独立revision每次成功写增，旧延迟save不得覆盖后来的clear。只human owner-admin可写/读自己的偏好；reader/Agent/task都403，外部请求不能指定tenant/owner/actor。

最小UI：结果卡“保存线索”“不相关”，本人跟进面板saved/dismissed筛选列表，点击查看当前详情，清除/恢复需当前可用。dismissed不自动通知发布者，仅本人的human discovery在SQL过滤早于LIMIT时排除；Agent发现结果不随此偏好变化（不通过差异暴露跟进状态）。saved不影响对方发现排名。查询不留存；跟进状态审计只动作/对象引用/revision，不含正文或搜索词。

## 实施接口（待角色反例复核）

另模块 FollowupService(composition)，复用OpportunityService._live/_human/_current/detail。
GET /v1/opportunities/followups?state=saved|dismissed&after=...&limit=1..20 默认10 -> {items,next_cursor}
POST /v1/opportunities/followups body {profile_id,state:saved|dismissed|cleared,expected_revision:int>=0} -> {profile_id,state,revision,available,item:Item|null}
GET /v1/opportunities/followups/{profile_id} -> 私有状态/当前可读Item或默认state:cleared,revision0，默认查询仅合法profile_id且本人；不返回他人状态。
static路由在/v1/opportunities/{profile_id}之前。
Item遵循已有机会详情不回私有来源。
列表items={profile_id,state,revision,available,item:Item|null}，无label/content快照，无query；只有当前可用时item包含正文/地址。分页按profile_id字典序，以本人状态表先限量，不计算对方隐藏计数；状态表PK本人tenant/domain/owner_actor/profile_id，最多200活跟进(saved/dismissed)条，cleared墓碑计入总2000条用于限制滥用，触顶429明确说明清除活引用后可继续保存已有墓碑。墓碑无限增加将触顶，本片不清理它们，后续需可审计策略，不做暗中删除。

增量SQLite/PG `opportunity_followups`: tenant_id,domain_id,owner_actor,profile_id TEXT, state CHECK..., revision INTEGER>=1, updated_at REAL；复合PK，无目标FK防对方删除导致本人的CAS历史消失。profile_id形态为现有真实mem_+32hex（已核实store.next_id）。加state/owner索引。
写事务按followup-owner:<identity> advisory锁+live account/key/session顺序+state行锁；原profile current验证；不锁profile跨多个模块导致死锁，保存只是引用不授读取权。列表当前Item重验；旧expected_revision拒绝409。Query/Agent不建立偏好索引。

## 独立复核后的定案

先验expected_revision再配额。仅新row检查总2000，既有row任何更新/clear不因总额拒绝；仅从cleared/无row进入saved/dismissed检查200活额度，saved↔dismissed不增加。quota与写同owner锁，不能跨会话绕过。GET列表不可读不返回他人状态或存在性；当前失效仅已有私人引用的unavailable占位，new save/dismiss统一404。重新可见时可以展示当前Item，不把旧许可/旧内容恢复；用户可清除。页after只profile_id，不包含query/他人字段；limit bounded，错误固定，无FastAPI输入回显（沿现机会固定ValidationError处理）。

并发语义：保存是私人引用，不是持续读取授权；校验时可见，写后可能立即不可用。保存/忽略后响应再次读取当前机会，失效只返回available:false，不含旧Item；不声称跨profile撤回严格线性化，也不锁跨模块profile。所有后续列表/详情再次校验。清除随时可用；恢复saved/dismissed需请求检查时当前可用。200活触顶可清除腾活位；2000总触顶时清除不腾新profile位，只能更新已有引用或等将来经授权的维护策略，提示需区分，不能虚假引导。

稳定引用语义定案：跟进的是同一profile_id的当前线索，不是认可某一版本。画像重新获得有效机会许可后，已有saved可展示当时最新内容；dismissed继续对本人human查询隐藏，直到清除或改saved。只在当前机会门禁重新允许时展示，不恢复旧内容或沿用旧用途；界面说明“跟进当前画像，内容与可见性会变化”。分页即使整页unavailable也按本人的引用after继续，不因有效Item为空截断next_cursor。
