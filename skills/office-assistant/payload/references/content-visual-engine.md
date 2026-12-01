# 内容与视觉交付引擎

完整交付包、专业排版、数据看板、管理层汇报或需要“生成后直接可用”时读取。它不是 Word、Excel、PPT 三套提示词，也不让模型直接拼 OOXML；所有格式共用一条语义与验收链：

```text
本地 MaterialBundle
  → CommunicationIntent + VisualDirection
  → OfficeProject 事实与来源
  → ContentVisualPlan：一条叙事、多个格式角色
  → OfficeCLI 确定性执行
  → DOCX / XLSX / PPTX / PDF 真实渲染与回读
  → 五维评分、确定性修正或候选淘汰
```

## 合同边界

启用时同时设置：

- `goal.materialBundleVersion=1`：每个 source 必须在 `materialBundle.items` 中恰好出现一次。
- `goal.qualityEngineVersion=1`：最终产物必须进行结构、视觉、事实、表达和可编辑性验收。
- `goal.contentVisualEngineVersion=1`：必须在同一个 `communicationIntent` 中提供 `visualDirection`，并提供 `contentVisualPlan`。
- `goal.adaptiveCompositionVersion=1`：要求每个布局同时声明主体焦点、文字安全区、阅读顺序、密度预算和品牌配置五种构图信号；旧项目不声明即可保持兼容。
- `goal.visualAssetEngineVersion=1`：允许同一个 OfficeProject 使用本机、来源化、内容去重的 `visualAssets`；图片字节和路径不会进入云端规划请求。

`visualDirection` 记录视觉目标、语气、信息层级、构图指导、图片策略、用户/品牌/内容/可访问性/交付约束、明确排除项和采用的默认值。它只约束结果，不选择固定模板。用户明确要求优先于默认值；任何默认决定都必须在 `assumedDefaults` 中可见。

`contentVisualPlan` 只描述叙事章节、各交付物的开放式 `layoutIntent`、内容块角色、密度和溢出策略；不得出现 OOXML、DrawingML、绝对坐标、字体测量值或应用私有对象。`layoutIntent` 必须说明选择理由、阅读流、层级、构图、引用的视觉约束和随内容变化的适配规则，不得以 archetype 或固定页序代替用户需求。每个表达选择恰好进入一个 narrative section，每个非 PDF 交付物恰好绑定一个 layout，block 的 factRefs 只能来自所属 section。每个带事实的 block 还必须在同一交付物拥有兼容的回读证据：表格对应 `table`、图表对应 `chart`、图形对应 `diagram`，KPI/正文至少对应可见 `claim` 或表格；否则计划在生成或结算前被拒绝。

## 内容驱动的动态构图

动态构图不是一组固定页面骨架。规划先判断内容角色，再由本地执行根据真实文本、图片和客户母版求解：

- 结果：KPI 数字与直接结论。
- 趋势：图表、门槛线与异常标注。
- 产品：用户自己的产品主图、主体焦点与局部说明。
- 案例：场景照片或业务截图与来源证据。
- 流程：同一 DiagramSpec 的可编辑图形。
- 对比：前后对照、方案差异或竞品矩阵。
- 风险：风险矩阵或阻断清单。
- 行动：时间线或责任矩阵。

启用 `adaptiveCompositionVersion=1` 时，`layoutIntent.compositionDrivers` 必须完整包含 `subject_focus / text_safe_area / reading_order / density_budget / brand_profile`。这些是求解约束，不是坐标，也不能把同类内容永远锁死为一种版式。产品、案例或图片块必须绑定真实 `assetRefs` 和用途；PPT 对应页面重复相同资产引用，便于回读证明 Word、PPT、PDF 使用的是同一图片。

本地执行器必须在写入前读取实际文件，而不是仅按计划估算：PPT 使用页面尺寸、文本/图形包围盒和网格占用求解最大安全区域，并依据页面明暗底选择 Logo/主体变体；Word 将图片锚到匹配叙事标题后的真实段落；Excel 将图片放在已用数据区旁或其下。插入后的稳定 placementId、坐标/锚点、实际变体、资产哈希和宽高比必须再次回读；正文与主体焦点重叠会阻断交付。派生 PDF 还要从章节标题或明确幻灯片确定目标页，并在预计区域像素中匹配到所选资产。求解失败必须返回“拆页或调整内容”，不得退化为固定骨架或覆盖现有内容。

## Word 专业排版

根据用户要求、既有章节、事实优先级和打印目标形成布局意图。管理摘要、证据、风险、行动、附录等只是可用内容角色，不是固定章节清单；用户要求不同结构时必须服从用户。标题层级不跳级、长段拆分、宽表横向或转附录、主文档与附录分工，不通过缩小字号把内容硬塞进一页。旧文件修改继续走 fidelity snapshot/diff；排版引擎不能成为重建客户文件的借口。

## Excel 分析与看板

先确认业务问题，再根据输入字段、公式关系、分析深度和用户指定的工作表组织方式形成布局意图。KPI、趋势、假设、计算、登记、校验和敏感性只是内容角色，不是固定看板骨架。必须检查分类轴、系列、单位、分母、时间顺序和来源公式；数据权威表、计算表、展示表按真实需要分层，不能让装饰图表取代可核算数据。打印先适配宽度、重复表头，再分页，不用大面积空白冒充完成。

## PPT 故事线与页面构图

根据用户的讲述方式、会议节奏、母版能力和内容密度形成页面构图。决策、结论、证据、风险、方案和行动只是叙事角色，不是固定页序。通常一页围绕一个核心信息，标题直接表达结论；用户明确要求信息墙、对比总览或其他结构时，在可读性验收通过的前提下按要求执行。每页主视觉数量由内容关系决定，超出密度预算就拆页，不缩成不可读的小字。图形继续使用 DiagramSpec → 原生 Shape＋Connector，不建立孤立的“画图模式”。

## 渲染—评价—修正

单个候选先运行 `officepdf project-execute`；它只有在实际文件生成、PDF 派生和全部验收通过后才原子提交。需要比较排版候选时，创建最多三个候选 OfficeProject，候选只允许声明以下确定性修正：

`reflow_text`、`split_overflow`、`fit_table`、`relayout_chart`、`relayout_visual`、`contrast_theme`、`move_appendix`。

然后运行：

```text
python <Skill目录>/scripts/refine-delivery.py --manifest <候选清单.json> --output-dir <最终目录> --officepdf <绝对路径> --officecli <绝对路径> [--browser <绝对路径>]
```

候选清单格式：

```json
{
  "schemaVersion": 1,
  "candidates": [
    {"candidateId": "balanced", "project": "balanced/office-project.json", "repairActions": []},
    {"candidateId": "split-overflow", "project": "split/office-project.json", "repairActions": ["split_overflow"]}
  ]
}
```

候选文件必须已经体现其声明的确定性修正；`repairActions` 是可审计来源，不是由脚本临时猜测或重写文档的指令。第二个及后续候选必须与前一个项目内容不同并声明修正动作。脚本逐个执行真实生成，然后再以独立的 `project-check` 和独立渲染目录复验；只接受 `deliveryStatus=deliverable`、五维自动化门禁通过且独立复验通过的候选，再按结果选择最高分并把最终目录一次性提交。该结果只证明技术可交付，不替代 Microsoft Office/WPS 实机证据和人工逐页视觉判断。没有候选通过时返回 `refinement.no_accepted_candidate`，不得交付评分最高但仍失败的文件。模型只提出章节与版式候选；本地 Runtime 才能判定是否通过。

## 交付判断

最终回执同时包含：

- `quality`：结构、视觉、事实、表达、可编辑性五维结论。
- `contentVisual`：叙事章节、各格式自适应布局意图、约束绑定、内容块数量、事实块的回读证据闭合数量和最多修正轮次。
- `officeIssues`、`evidenceChain`、`acceptance`：可复核的底层证据。

只有 `deliveryStatus=deliverable` 且全部强制维度通过，才能汇报“技术可交付”。没有跨端实机和人工逐页证据时不得升级成“付费级视觉通过”。`needs_confirmation` 必须把人工确认点原样给用户；`undeliverable` 不生成伪成功结果。
