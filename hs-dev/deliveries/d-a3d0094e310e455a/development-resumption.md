# 用户续做与独立工程调查

用户本轮原话：使用 本 Skill 开发 metamemory 这款产品。
该指令延续此前开发授权、整体平台定位及过程记录要求；不是完成某一次公司查询。

实际调查：读取api/app.py、protocol/intents.py、protocol/governance.py、domain/repository.py和现有真实TCP测试。现有意图subject取认证actor；授权有tenant/domain/purpose/TTL；关系表不存在。context入口丢弃scope/purpose。
独立产品角色建议：关系不等于授权，第三人提及不等于意愿；共同记忆、撤回、异议与交易证据需分别处理。先实现社交记忆共享基础，不宣称全部商业功能已交付。
独立工程角色建议：复用真实Key身份、意图与授权；关系操作与其生成的授权同事务；只能撤销本关系关联授权，不误伤独立授权。

工程选择：首片使用API Key对应的tenant/domain/actor身份；tenant是工作区，不冒充自然人。跨个人演练用独立tenant，组织共享工作区的现有可见性另有边界。没有身份认证合作或真实用户招募。
本地保守行为：未受托Agent和reader不能变更关系或替用户共享；联系人需对方接受；仅共享本人明确声明的生效意图，目的须显式列出。该选择用于减少本地实现副作用，不授权第三方记忆商用或生产发布。
