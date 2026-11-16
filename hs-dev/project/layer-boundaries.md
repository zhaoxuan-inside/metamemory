> 现行补充：三层记忆、本人归属、用户开启画像和公开/联系人受众以[memory-layers.md](memory-layers.md)为准；本文此前实际记忆直接分享和同tenant共享的描述属于已被覆盖的旧切片。联系人关系与其他未冲突规则继续有效。当前接口见[layer-api.md](layer-api.md)。



<!-- hs-output:B2.O2:start -->
## 异常、边界与设计期关联

适用范围：metamemory 公开信息的默认用途规则

### 拒绝、重复、取消、中断和部分失败后哪些效果已发生，允许下一步是什么？

拒绝场景：他人Agent用search/context/直接读取/grep/history/任务或Console请求实际/敏感内容；本人Agent无敏感授权、已到期、已撤回或委派无效；画像结果带出原文/定位/私有处理元数据。新请求都需当前裁决，不能只在展示末尾删正文。

状态：supported；依据时点：current；依据：layer-decision, development-resumption

### 行为关联哪些功能、用例和实现位置，尚未存在的对象如何标记为计划？

设计关联：ReadScope在FTS/向量/图/时间线候选前过滤；arbiter逐对象复核；history逐版本过滤；grep按原文层与所有者过滤；任务/SSE/确认卡片/Console只输出本人可读字段；外部模型单独检查，不从读取许可推导任意供应商出站。实现和测试路径仍属于计划，不能写成已通过。

状态：supported；依据时点：current；依据：layer-decision, development-resumption

### 重复、取消或部分失败已经产生效果时，剩余状态与允许下一步是什么？

层级变更、授权撤回、Key撤销及来源修订要使相关许可或画像失效；派生画像是新对象，不降低原记录层级。多源画像保留源版本依赖，外部响应不返回私有原文或内部坐标。无owner/分类依据的旧数据不自动认领、迁移或发布；等待用户逐项授权的整理流程。

状态：supported；依据时点：current；依据：layer-decision, development-resumption

### 达成判据

- 异常不是笼统“报错重试”，已发生副作用有明确语义。：supported；异常不是笼统“报错重试”，已发生副作用有明确语义。 已明确本轮读取上限、实际冲突、反例和局部阻断；未定发布规则不作接受结论。；依据时点：current；依据：layer-decision, development-resumption
- 计划引用没有冒充已经实现或执行。：supported；计划引用没有冒充已经实现或执行。 已明确本轮读取上限、实际冲突、反例和局部阻断；未定发布规则不作接受结论。；依据时点：current；依据：layer-decision, development-resumption

证据与结论边界：完成的是分层读取契约；画像发布方式、受众及商业许可仍未确定，新策略尚未实现或验证。

<!-- hs-output:B2.O2:end -->
