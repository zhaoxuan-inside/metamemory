

<!-- hs-output:B2.O3:start -->
## 规则取舍与回答后反例复核

适用范围：metamemory 用户自选画像的机会发现

### 规则冲突有哪些后果、候选与建议，谁作出决定？

独立角色提出标签、独立卡、收藏及合作类型，主实现者选择已有画像+单独元数据、临时query、供需两类+主动邀请以形成较小完整闭环，减少额外外露和状态。涉及的数据均由将来的真实使用者在明确界面主动选择；测试只用合成身份。没有把默认发布当无限商业使用。

状态：supported；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

### 回答能否处理历史、交接或边界反例，哪些功能需要同步？

反例带来的具体修正：独立metadata CAS避免延迟重开；地址必须在预览中明确；本人排除用owner不是actor；POST避免query进入URL；来源/画像/关系/账号变化同时约束发现与详情，不能只隐藏按钮或过滤已排序结果。页面、API、SQL、审计、解释与邀请入口共同实现/验证。

状态：supported；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

### 负责人回答后出现历史或权限变化反例时，原决定是否足以处理，需同步哪些功能？

当前没有需要负责人补个案才能继续的阻断。扩大到读取实际/敏感匹配、第三方出售/训练、外模型、自动触达、收费成交才需额外业务/用途决定；只阻断这些后续工作。当前B2为产品方案，尚未实现或验证机会匹配；主目标持续推进，账号/本片阶段提交都不是整个社会数字孪生已完成。

状态：supported；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

### 达成判据

- 角色共识没有代替负责人决定。：supported；角色共识没有代替负责人决定。 用户决定与工程提案分开；真实独立反例已处置，待实现/待外部决定范围保持可见。；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review
- 未决取舍仅阻断依赖范围，受影响功能同步。：supported；未决取舍仅阻断依赖范围，受影响功能同步。 用户决定与工程提案分开；真实独立反例已处置，待实现/待外部决定范围保持可见。；依据时点：current；依据：user-answers, account-resumption, layer-decision, profile-presentation-decision, opportunity-product-proposal, opportunity-engineering-review, opportunity-independent-acceptance, opportunity-candidate-review

证据与结论边界：仅本地产品行为契约；无机会功能实现或匹配效果验收，不代表商业数据许可或交易授权。

<!-- hs-output:B2.O3:end -->
