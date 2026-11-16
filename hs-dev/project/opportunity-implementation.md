# 机会发现实施方案（待实现）

产品方案见opportunity-behavior.md，异常/权限见opportunity-boundaries.md；此文件只记录技术实施选择。

1. 新增逐profile机会元数据（方向、active、expires_at、profile_revision及自身CAS revision）；增量schema，不为旧画像自动启用。
2. 人类owner管理，沿用Cookie CSRF/Origin与API role；显式确认预览画像+联系地址，关闭仍需CAS但允许已失效画像。
3. 独立POST发现和当前详情路由，SQL权限/用途/自排除先于排名与LIMIT；本地文字交集、确定性顺序、解释未核验，返回前重新读取可用集合。query只在内存，不复用有query审计的search、不建全局缓存、不调用模型。
4. 网页先增加逐画像参与预览/开关与临时供需发现；候选由本人点击现有关系邀请，失败不自动重发。实现/验证和产品方案分别阅读。
5. 实际双后端、HTTP和Chrome验证默认不参与、CAS延迟重开、无私有输入、对向、撤回/到期/源/关系/账号失效、详情地址投影及无自动触达；同版全回归后提交。
