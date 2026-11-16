# 机会发现组件合同（工程选择，非用户逐项确认）

只用现有画像内容；元数据与机会用途独立。供需仅offer/need，互补匹配；协作、收藏、自动触达与交易不在本片。query POST临时输入，不进记忆/任务/缓存/审计/指标标签或URL，不调用模型。开启前显示实际画像+mm://tenant/domain/owner联系地址，主动确认并绑定版本，默认关闭，days=1/7/30（默认7）；地址只在明确机会用途的当前有效结果/详情中输出。

## 模块分工

- engineering实现 `metamemory/src/metamemory/protocol/opportunities.py` 的 OpportunityService(composition)，OpportunityError(code,message,status=400)；双schema `sqlite_opportunity_tables.sql`/`postgres_opportunity_tables.sql`。仅外置镜像，Root串行managed apply。
- Root负责app.py路由与中间件接线、PersistentMemoryStore schema加载、layers._view增加本人opportunity元数据、文档/验证整合。
- 产品角色实现social.html/js、console proxy、check-opportunity-browser.mjs（真实HTTP/Chrome），不触app/核心。
- 独立验证角色实现test_opportunities.py和test_opportunities_postgres.py，真实HTTP+SQLite/PG，复用scene mixin无重复Test导入。

OpportunityService方法返回dict或抛固定中文OpportunityError：
`settings(identity,profile_id)` 本人human-admin -> Settings；
`configure(identity,body)` 本人human-admin -> Settings；
`discover(identity,body)` 活human/Agent客户 -> {items,partial,rule_version:'profile-terms-v1',unanswered:'NO_VISIBLE_MATCH'|null}；
`detail(identity,profile_id)` 活客户 -> Item或404统一不可用。
所有方法重验Key/current account/session，typed task拒绝；task receipt不能做跨人发现。identity来自原ApiKeyStore，credential_kind browser用purpose browser重验，否则api。

Settings={profile_id,revision(无行0),enabled,effective,kind(offer|need|null),expires_at|null,profile_revision(同意版本|null),current_profile_revision,profile_published,preview:{content,contact_address}}。enabled是元数据，effective必须同时当前已发布profile/来源/账号/受众/绑定版本/期限有效。settings仅本人可读，允许看自己draft/失效profile用于关闭/预览；不能返回他人是否存在。

configure body={profile_id,enabled:bool,expected_revision:int,profile_revision:int,kind:'offer'|'need',days:1|7|30,confirm:true}；启用需当前已发布有效profile、profile_revision等于当前m.revision、confirm严格true。关闭只需本人对象+enabled:false+expected_revision，画像已失效也可关。无row revision0；每次状态写入自身revision递增；延迟旧enable不得覆盖新关闭。kind或期限变更视为重新启用且重新确认；原图像内容或受众更新也需再次确认。失败不顺带发布画像，不取消已有社交邀请。

Item={profile_id,content,kind,contact_address,expires_at,revision,profile_revision,confidence_label:'unverified',basis:'文字重合仅作线索，供需方向由发布者选择，合作待双方确认',matching_terms:[...]（discover有、detail空）}；不得携带source_ids/anchor/私有元数据/推断资质/收益或成功率。contact_address使用encodeURIComponent语义的opaque mm://tenant/domain/owner，不用Agent.actor，不公开用户名/账号ID。本人排除按tenant+domain+owner_actor。

## HTTP / 代理

GET /v1/opportunities/settings?profile_id=... ->Settings
POST /v1/opportunities/settings ->Settings（Cookie需CSRF/Origin，由既有中间件）
POST /v1/opportunities/discover ->发现结果，body={query:str(2..256非空字符),kind:'offer'|'need'(查找者自己的方向),limit:int1..20默认10}
GET /v1/opportunities/{profile_id} ->当前可读Item
console /api/opportunities/...同路径映射，query只POST body，方法白名单/无redirect/Cookie/CSRF/Origin沿用。
/v1层Error转code/status，不透输入；响应no-store。不是调用旧protocol_search（该路会保存query）。

## 数据 / 查询

opportunity_listings：profile_id TEXT PK FK memory_entries ON DELETE CASCADE；tenant_id,domain_id,owner_actor TEXT非空；kind TEXT offer|need；enabled INTEGER0|1；revision INTEGER>=1；profile_revision INTEGER；expires_at REAL/DOUBLE PRECISION；updated_at REAL/DOUBLE PRECISION。旧画像无行默认关闭，不回填旧状态。元数据内容只这些，query不落表。

写事务复用既有memory-policy:<id>锁，并行锁profile的memory_entries/memory_access及本metadata，检查owner、人类权限、expected_revision与当前profile_revision。禁body owner/tenant/role接管。

读侧使用现有ReadScope对普通画像“可读”的完整门禁（底层purpose='search'仅判其本身可展示），再额外JOIN自己的独立用途元数据；不是将旧search授权当机会同意。显式profile层+published、m.revision=o.profile_revision、enabled且未到期，账号/来源/关系都继承当前策略，候选必须e.valid_to IS NULL且not conflict_pending。SQL在LIMIT/排名之前过滤，排除本人。普通画像发布、L5与旧grant都不能让无metadata对象进候选。只从可见画像文字和临时query取最多12个字词（ASCII>=2词或中文二字），本地casefold文字包含交集，不断言真实供需。SQL以实际重合数降序、profile_id升序，limit+1支持partial；返回前再复验当前ID集合。无全局pair缓存、无分页cursor、无私有源查询补词；details每次同样判定。

layers._view本人返回可追加 opportunity:{revision,enabled,effective,kind,expires_at,profile_revision}（无行默认关闭）；不把这些直接加普通external_view，地址仅新机会投影。
