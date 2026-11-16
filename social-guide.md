# Metamemory 本地试用

当前可操作切片提供本地自助账号、三层记忆、联系人、用户开启的画像展示和 Agent 搜索。当前提供有限的供需线索发现；尚未开放公网注册，也未完成企业认证、共同记忆、自动引荐与交易。

## 运行

需要Python 3.12及已有工程依赖。按[部署说明](metamemory/deploy/README.md)配置外部数据目录和凭证，SQLite数据放本机盘，不放共享源码目录。

```sh
python metamemory/bootstrap.py --config /你的外部配置/metamemory.json --role all --host 127.0.0.1 --port 8000
python metamemory_console/server.py --api-url http://127.0.0.1:8000 --port 8100
```

打开 http://127.0.0.1:8100/social ，选择“注册新账号”。用户名为3–32位字母、数字或短横线，密码15–128个字符；注册后自动进入自己的新空间。当前仅允许本机连接，没有自助找回功能，不会按同名认领旧CLI空间。

已有API Key可展开“高级接入”使用原凭证。新注册用户无需CLI引导；平台运维Key须由本机显式 --create-key --operator 创建，普通账号和原admin都不会自动获得全服务指标/审计核验权限。

## 使用

1. 保存记忆时选择敏感或实际，默认敏感。实际不代表已证实。
2. 查看自己的三层记忆。自己的Agent默认可检索实际层；敏感条目可指定Agent Key、用途和期限授权，随时撤回。
3. 选择来源，整理一份单独画像，先保留为草稿。预览后选择仅联系人或全公开，由本人开启展示；可停用。
4. 交换联系地址并互相接受。联系人能看到对其开启的画像，不能看到实际或敏感原文。
5. “本人记忆”只查本人；“可读记忆与画像”同时查本人可读内容和受众允许的画像；“全公开画像”只查公开画像。Agent使用相同权限规则。

## 账号与 Agent

在“我的 Agent”中命名并创建凭证，明文只展示一次；交给自己的 Agent 后关闭明文。遗失时撤销再创建，列表不能取回秘密。Agent可读取实际记忆和受众允许的画像，也可提交原文和候选意图；敏感条目仍需逐项授权。

网页登录与Agent相互独立。退出当前或全部网页会话不会撤销Agent，也不取消已受理的普通整理。任务有单独的取消按钮，取消保留原文和已完成条目。改密终止旧网页会话及旧密码版本的整理任务，并明确选择是否同时撤销Agent（默认勾选）。

网页登录闲置30分钟、最长12小时失效，期限是可配置的本地工程默认。Cookie为HttpOnly、SameSite=Strict，不存浏览器本地存储；状态变更检查CSRF和Origin。当前本机HTTP入口不代表已完成公网身份、安全部署或生产容量验收。

网页记忆只做本地NLP整理。后台授权只限本次来源、固定流程、输入和版本，有独立期限，不是永久本人凭证；不调用外部模型、不匹配旧实体或跨旧来源关键词。高级API Key模型能力仍按原有效授权与配置运行。

## 发现供需线索

先发布一条画像，选择受众；然后在该画像下点击“预览并设置供需发现”。核对展示内容与联系地址，选择“我提供”或“我寻找”，明确同意并选择1／7／30天后开启，默认7天。普通画像发布不会自动参与机会发现。

在“发现供需线索”中输入临时关键词与自己的方向。你寻找的内容只匹配声明提供的画像，反之亦然；无需先公开自己的查询或需求。候选只来自对你当前可见、另行加入且未过期的画像，排除自己。规则只做英文/数字词和中文二字的文字包含匹配，不代表已核实需求、资质或合作承诺，不支持任意语言转写或语义理解。结果最多20项，页面当前展示前10项，不代表全网完整覆盖。

查询使用独立POST，只在本次请求内处理，不存记忆、任务、审计、模型调用或缓存。卡片可查看当前画像；只有你点击“发起连接邀请”后才创建待对方接受的联系请求，不会因为搜索而自动联系。

关闭机会不关闭普通画像，也不删除已发出的邀请。机会到期、画像/受众修订、来源失效、账号停用或联系人关系结束后，后续发现和旧详情链接重新判断权限；不能追回已查看或复制的内容。画像修订后需重新预览确认，延迟旧开启请求不能覆盖新关闭。

## 保存与整理线索

候选卡中可选择“保存线索”或“不相关”。它们是本人私有的界面状态，不通知发布者；跟进面板可查看、恢复或清除。当前只供本人使用，Agent不能读取或管理这些偏好，Agent的发现结果也不受它们影响。

保存的是当前画像的引用，不保存对方正文或联系地址快照。画像关闭、到期、来源失效或关系结束后，列表显示“当前不可用”，仍可清除；重新获得有效机会许可后，同一引用可展示最新内容。“不相关”会继续隐藏同一画像，直到你恢复或清除。保存不延长许可，也不代表认可未来改版内容。

最多200条正在保存／忽略的线索，清除可释放活跃名额；最多2000条引用记录，包括用于防止旧请求覆盖清除的历史版本。达到总记录上限后仍可更新已有引用，但清除不会腾出新的引用位置。当前不会自动清理这些历史状态。

## 已知边界

旧实际记忆直接分享已被上述规则覆盖，历史授权不能越层。同一工作区内不同owner彼此隔离。无owner的旧数据不自动认领或重分类，需单独授权整理。条目改为实际不自动放开包含其他敏感信息的整段原文。

敏感授权仅允许该Agent按许可读取，不授权向任意模型供应商传输。敏感和未知来源当前禁止模型出站，外部画像搜索使用本地检索。真实模型效果尚未验收；没有模拟模型成功。

任务/进度只展示状态，Console不返回原文复核队列。旧无凭证任务需本人重新提交；定时任务需要配置活credential_id。撤回只约束后续平台读取，不能追回已复制的内容。本次没有迁移真实旧数据、公开部署或push。

## 复验与过程

```sh
python -m unittest discover -s metamemory/tests -p 'test_memory_layers*.py' -v
python -m unittest discover -s metamemory/tests -p test_social.py -v
python -m unittest discover -s metamemory/tests -p test_social_postgres.py -v
python -m unittest discover -s metamemory/tests -p 'test_accounts*.py' -v
node metamemory/tools/check-social-browser.mjs /实际Python解释器 /本机临时工作目录
node metamemory/tools/check-accounts-browser.mjs /实际Python解释器 /本机临时工作目录
node metamemory/tools/check-opportunity-browser.mjs /实际Python解释器 /本机临时工作目录
node metamemory/tools/check-followup-browser.mjs /实际Python解释器 /本机临时工作目录
```

PostgreSQL使用测试专用容器或DSN，禁止指向生产库。浏览器使用实际Chrome和隔离HTTP服务，截图落指定外部目录。

[产品方案](hs-dev/project/memory-layers.md) · [实现说明](hs-dev/project/layer-implementation.md) · [接口](hs-dev/project/layer-api.md) · [实际验证与限制](hs-dev/project/layer-result.md)。hs-dev/execution保留方案、前像、真实失败和验证日志；hs-dev/deliveries保留原始用户决定与进展。

补充：检索查询的外部向量化当前默认关闭；本地全文、图谱、时间线与情境召回可用。实际来源的写侧模型处理仍需有效身份和配置，真实网关质量本轮未验证。普通界面保存走原文摄取与真实Worker，形成event条目，不生成需求意图。

后台Webhook仅发送任务状态、任务ID及节点ID。历史待发送回调也在投递时净化并重新签名；本次未迁移或清理真实队列原文。内部任务记录继续保留，外部回调不携带记忆内容。

本轮账号实现、实际验证和剩余边界见[账号结果](hs-dev/project/account-result.md)；产品方案与运行/接口设计保留于 account-behavior.md、account-runtime.md、account-api.md。

[机会产品方案](hs-dev/project/opportunity-behavior.md)与[机会实现及验收](hs-dev/project/opportunity-result.md)分开阅读。企业核验、共同记忆、反馈收藏、自动引荐、第三方商业使用和交易保留为后续能力，不能由本地关键词线索推断已完成。

私人跟进方案与当前实现分别见[跟进行为](hs-dev/project/followup-behavior.md)和[跟进结果](hs-dev/project/followup-result.md)。
