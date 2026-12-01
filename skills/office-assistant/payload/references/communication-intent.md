# CommunicationIntent：一套材料只讲一个清楚的故事

`communication-intent-v1.schema.json` 是完整交付包的唯一沟通合同。它不替代 OfficeProject，也不另建一份智能计划：本地先从 Word、Excel、PowerPoint、PDF、图片或结构化材料中建立 `sources / facts`，再把 CommunicationIntent 写入同一个 OfficeProject，随后才规划交付物和 DiagramSpec。

```text
本地结构化材料与候选事实
  → CommunicationIntent：受众、决策、主张、事实优先级、表达选择、密度与行动
  → OfficeProject：统一事实、品牌、模板与跨文件角色
  → DocumentPlan / DiagramSpec
  → OfficeCLI 确定性生成
  → 结构、语义、视觉、事实一致性和人工确认点验收
```

## 必须建立的内容

- `audience`：主要受众、专业程度和阅读场景。不要用抽象人格或情绪词替代真实读者。
- `decisionGoal`：读者需要理解、批准、选择或执行什么。
- `coreMessage`：全部交付物必须共同支持的一句话。
- `informationPriority`：把 `evidenceRefs` 中的项目事实恰好分到核心、支撑和附录三级；不得复制、遗漏或引用不存在的 factId。
- `representationChoices`：为每组事实选择正文、表格、图表或 DiagramSpec，并记录用途和原因。正文、表格和图表通过 deliverable 的 `communicationChoiceRefs` 落到对应格式；选择图形时预先给出唯一 `diagramId`。
- `densityBudget`：总页数可选；必须给出单图节点预算、正文密度和超限后的拆图/附录策略。它是任务预算，不是固定的图文比例。
- `actionContract`：需要行动时只指定一个最终负责角色，并记录行动、时间、验收标准、里程碑、资源、依赖、量化门槛和升级规则；不需要行动的材料可以为空。缺少其中任一执行条件时进入用户确认，不能用泛化口号冒充行动方案。
- `humanReviewPoints`：只有需要用户作出判断、承诺或确认的内容才进入；阻断项未确认前不得把推断写成既定事实。

## 表达和验收规则

1. 先确定受众与决策目标，再选择 DOCX、XLSX、PPTX、PDF 及各自角色。
2. 结论、事实、判断、行动分层。PPT 默认一页一个核心信息，标题表达结论而不是泛化主题。
3. 图表必须回读分类轴、系列、尺度、百分比、单位和来源范围；视觉上成立但业务含义错误仍是失败。
4. 会议材料保留不同意见、决策方式和未决事项，不把不确定内容改写成一致结论。
5. 超过密度预算时使用主文档＋附录或主图＋分图，不缩小文字硬塞一页。
6. 交付回执说明修改了什么、保留了什么、哪些内容仍需人工确认。
7. 默认交付可编辑源文件；PDF/SVG 只是同步交付表示。

不要把“有温度”、固定图文比例或情绪感受做成硬门禁，也不要让模型据此直接修改 OOXML、坐标或 Connector。最终质量仍由事实回读、视觉检查、可编辑性和行动闭合证明。

## DiagramSpec 绑定

DiagramSpec 继续使用原有 `factRefs`，不复制证据系统。由上层规划把所选 `representationChoice` 写入 `communication`：`intentId / representationChoiceId / purpose / audience / desiredResponse / coreMessage / maxNodesPerDiagram`。服务端在结算前验证这些值与 OfficeProject 完全一致；OfficeCLI 只执行布局、密度和格式验收，不重新解释沟通意图。
