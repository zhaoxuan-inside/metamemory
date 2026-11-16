# 私人线索状态：独立工程复核（调查建议，未实现）

## 推荐最小模型

增加独立SQLite/PostgreSQL schema，不修改已应用机会DDL。`opportunity_followups`以(owner_tenant,owner_domain,owner_actor,profile_id)为联合主键，state=saved/dismissed/cleared，revision>=1、created_at、updated_at。只存对方profile opaque引用；不存正文、地址、query、匹配词、来源IDs或用户自由备注。字段owner来自实时Human身份，不信body。

profile_id不要使用ON DELETE CASCADE：来源硬删仍需保留私有generic unavailable状态及CAS，避免清除/删除导致延迟旧请求以expected0恢复。若要FK，必须用独立不含对方内容的墓碑ID方案；最小实现不设profile FK。此处opaque ID仍是私有关系信息，不能因为不是正文就给Agent或operator批量导出。

cleared应保留墓碑和递增revision，而非物理删除；无行clear(expected0)同样写revision1。save/dismiss/clear每次写都检查expected_revision，不因重复目标state就跳过CAS检查。网络重试的已提交结果应显示冲突/刷新，不自动重新执行旧意图。

## 权限及事务

- 只有live human/admin且owner_actor=actor可用全部followup写入、列表和单项读取；Agent、reader、task均拒绝，同owner Agent也拒绝。不允许通过发现响应加入私人state字段给Agent。
- save/dismiss须在当前机会完整可读时才能新建/更改：复用OpportunityService实时裁决（不是普通memory read），包含独立机会同意、profile revision、TTL、受众/关系、账户/凭证状态和本人排除。clear只需本人状态对象，来源失效也能清。
- mutation按固定顺序：活账户/凭证→memory-policy:profile→本人followup锁→源profile/metadata与私人状态行锁；与现有opportunity.configure和auth改密锁序对照，不自行反向锁。SQLite单写锁，PG必须验证相同owner/profile并发save/dismiss/clear和源撤回并发。
- 校验与状态提交同事务：save先读可见但等待锁期间源已撤回，不能用旧读取结果写成功。操作完成响应的正文/地址由当前机会投影重读，不能从已保存snapshot恢复。
- 机会撤回不自动删除私人状态，但不能让状态授予任何读取权。列表只动态JOIN当前可读机会，失效项返回通用不可用引用；不要区分“账户停用/不再联系人/来源删了/画像撤回”，不返对方正文、地址、kind、旧expires或是否存在。

## API最小合同建议（等待协调者统一命名）

1. GET本人followup列表：按state、limit、稳定cursor，只取本人行；列表所有有效条目实时机会裁决，失效条目统一{profile_id,state,revision,available:false}。有效项可附当前Item，不能附旧版本内容。返回no-store。
2. POST状态变更：{profile_id,state,expected_revision}，状态严格saved/dismissed/cleared；不要通用patch允许owner、revision、updated_at。Cookie走既有Origin/CSRF，Bearer Human兼容。返回自己的metadata与当前available；参数和错误不回显私人query/对方内容。
3. GET单项如确有需要：与列表相同Human-only和裁决；不存在本人状态与不属于本人统一404。不要为了UI方便开放跨owner查询“是否有人保存此profile”。

Agent尝试应在授权层统一403，而不是返回saved_count=0或根据是否存在不同错误。operator只平台运维，不因operator权限读取私人跟进关系。

## 发现过滤

仅Human发现采用 `NOT EXISTS(SELECT 1 FROM opportunity_followups f WHERE f.owner_tenant=? AND f.owner_domain=? AND f.owner_actor=? AND f.profile_id=e.entry_id AND f.state='dismissed')`，放在词语计分/排序/LIMIT之前，scope-owner精确绑定。saved不排除，cleared不排除。不把过滤结果额外存缓存，不把followup状态写回profile。

Agent发现必须与同owner的followup完全解耦：不查表、不用其state过滤、不带state/计数/排序偏好。Human保存/不相关后，Agent结果集与排序应保持原规则相同。否则Agent即使不能列跟进表，也能对比被排除结果推断用户偏好。

## 确定反例与验收

- A保存B机会→B关闭机会/断联系人/源变更/TTL到期：A列表只能generic unavailable，详情仍404；可clear；绝不能展示旧地址。
- A dismiss后旧save请求迟到：expected_revision冲突，保持dismissed；clear后旧expected0同样冲突。
- 无记录clear创建墓碑；随后旧首次save(expected0)拒绝。物理删行会破坏此反例。
- B硬删除profile：A私有行仍存在但只generic unavailable，clear可执行；不能因为FK级联删除重置CAS。
- A保存后切到同tenant另一owner C：C不能看到数量、ID或时间；请求体伪造A无效。
- 同owner Agent分别调用list/get/mutate均拒绝；A dismiss前后Agent发现结果和排序相同；Human发现排除发生在LIMIT前，例如limit1仍返回下一个可见候选。
- save/dismiss与机会撤回并发：要么受撤回前当前版本授权完成，要么拒绝，不能撤回已提交后仍用旧snapshot成功。双PG连接实测，不能只用SQLite线程测试证明。
- 失效列表不区分原因；serialized响应中不含旧正文/地址、私有源引用、SQL异常正文。
- 人为异常使审计/状态写失败：同事务回滚；无半次状态，不删已存记忆。若记录审计，只有限动作，不用对方profile正文/query/地址。

## 唯一需明确的“恢复”语义

建议恢复就是state=cleared，解除dismissed过滤并清除收藏显示；不自动恢复旧机会展示、联系权限或对方内容。来源已失效时仍可clear，未来来源重新启用时不自动save。若“恢复”指dismissed→saved，则必须来源当前可读且再做CAS，不能混称两个效果。

## 对followup-contract精确复核

保留无row clear写revision1的建议。不能物理删墓碑，也不应因目标无效拒绝空clear。限定合法mem_32hex+每owner总2000，避免无限任意字符串空间；这不是验证目标存在，因此不产生外部存在性oracle。

配额必须在同一followup-owner事务锁内判断：先CAS，后判断状态转换，再写。仅新插行消耗2000总额；已有行clear/更新即使触顶也必须可操作。仅非active→saved/dismissed增加200活额，saved↔dismissed不增加；从saved/dismissed转cleared释放活额但保留总额。总额满时仍允许复用已有墓碑（若active额度有空），错误文案不能暗示clear会释放总2000。

静态/v1/opportunities/followups与followups/{profile_id}必须在/v1/opportunities/{profile_id}之前；同时保留原settings/discover在动态路由之前。proxy必须显式白名单和method，不能用通配任意路径。

合同不锁目标profile能减少跨模块死锁，但与严格“撤回先提交后不能创建新引用”的线性化承诺不能同时成立。私有引用不授读取权，因此可选择较小边界：保存依据请求中当时有效的当前读取，返回前再裁决，不回旧内容；保存后可能立即不可用，后续每次仍当前裁决。如果要求对撤回强原子排序，就必须引入共享profile锁与统一顺序，不能靠两次SELECT声称已证明。建议采用前者并明确，不为引用引入跨模块写锁。

配额可执行反例：199active+1cleared，两并发恢复只允许一个达到200；200active时saved→dismissed允许、clear允许、另新save429；总2000时已有clear/墓碑恢复仍允许，不允许新空clear；旧expected0请求在满额时优先409而不是429；跨owner各自配额互不泄露。
