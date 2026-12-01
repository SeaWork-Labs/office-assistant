# 交付质量引擎

完整交付包、修改客户旧文件、含业务图表或智能图形的任务读取。普通单文件读取或简单 PDF 页面操作无需启用。

## 单轨位置

```text
本地材料 / 企业记忆
  → CommunicationIntent
  → OfficeProject facts
  → deliverables + DiagramSpec + evidenceChain
  → OfficeCLI / OfficePDF 确定性执行
  → 结构、语义、视觉、事实、保真与增量影响验收
```

质量引擎不是另一套生成器。它只读取同一个 OfficeProject 和实际产物，把“文件能打开”提升为“内容可交付”。启用时设置 `goal.qualityEngineVersion=1`，并提供 `qualityPolicy` 与 `evidenceChain`；旧项目不声明该版本时保持原行为。完整交付包还应设置 `qualityPolicy.completeCoreChoiceEvidence=true`，保证每个核心表达选择中的每个核心事实都有最终产物证据，不能用“同一事实在别处出现过”替代当前结论、表格、图表或图形的证明。

## 用户可见结论

质量引擎必须同时返回五个机器可读维度：`structure`、`visual`、`facts`、`expression`、`editability`，并汇总为：

- `deliverable`：全部自动化硬验收通过且没有待确认的阻断判断；用户语言只能表述为“技术可交付”，不能据此宣称已经达到付费级视觉。
- `needs_confirmation`：文件本身通过，但仍有明确列出的人工判断或警告。
- `undeliverable`：任一结构、视觉、事实、表达或可编辑性硬验收失败；不得提交成品。

“需确认”不是成功的同义词。回执必须保留问题代码、产物、证据和人工确认问题。质量回执的 `deliveryClass` 将技术交付、需确认和不可交付分开；`visualEvidence.paidGradeVisualVerified` 在自动检查中固定为 `false`，跨 Microsoft Office/WPS 的真实应用证据和人工逐页复核必须另行记录，不能由结构校验或 PDF 渲染推断。

v1.3.15 随包提供 `references/paid-grade-visual-review-1.3.15.json`，以文件哈希绑定三组公开 showcase 的 39 张最终渲染页面和人工逐页复核结论。该证据只认证被列出的样例产物，不覆盖任意新材料，也不替代 Microsoft Office/WPS 实机打开与另存证据。

## 六个可感知质量目标

1. 目标明确：CommunicationIntent 的受众、决策目标和核心主张在各文件中一致。
2. 事实可靠：每个核心事实有唯一 authority，并能从最终产物独立读回。
3. 层级清楚：正文、表格、图表和 DiagramSpec 各自承担明确的信息角色。
4. 阅读负担合理：文字不裁切，PPT 无低对比度和重复项目符号，复杂图按语义拆分。
5. 可继续修改：可编辑源文件正常打开，旧文件修改通过保真差异清单。
6. 行动清晰：行动、负责人、时间和验收标准与事实引用闭合。

## 数据—结论—图表证据链

`evidenceChain` 的每条记录只绑定一个 fact：

- `claim`：正文结论；用 `pattern` 从最终文件读回事实。
- `table`：表格中的权威或消费值；用 `pattern` 回读。
- `chart`：同时提供可回读 `pattern` 和真实 `objectPath`。高价值图表还要闭合 `sourceRef + sourceObjectPath + sourceScale + seriesIndex + seriesName + valueIndex + category + formulaPath + formulaPattern`，逐层核对原始单元格、换算公式、分类轴、系列名称、系列数据和结论，不能只证明“图表对象存在”。
- `diagram`：绑定同一个 DiagramSpec 的 `diagramId`；不另造图形证据。DiagramSpec 自身的 factRefs、Connector 吸附、可见文字和 SVG/PDF 回读继续由图形验收负责。

核心事实没有可见证据、读回值与 authority 不一致、图表对象不存在，或出现配置为阻断的 Office issue 时，整个交付包失败。不要用截图、模型自评或调用成功代替实际回读。

`low_contrast`、`duplicate_bullet`、`font_substitution_risk`、`text_overflow`、`off_slide_content`、`text_occlusion`、`chart_category_series_mismatch`、`chart_series_name_missing`、`chart_unit_missing`、`chart_axis_label_density`、`chart_axis_series_semantics`、`chart_percentage_axis_format`、`chart_threshold_missing`、`excel_print_layout` 是质量引擎不可关闭的底线。即使调用方漏配 warning 严重度或 subtype，这些问题仍阻止交付；策略列表只能增加更严格的门禁，不能关闭底线。普通单文件的 `view issues` 与完整 OfficeProject 使用同一检查器，项目层只汇总、绑定证据和执行原子阻断，不维护第二套高级语义规则。

`contentVisualPlan` 的每个内容块必须记录 `visualForm`、`selectionReason` 与 `colorRole`；它们表达为什么当前内容采用 KPI、趋势、门槛、对比、风险矩阵、时间线、责任矩阵、决策契约、明细表或图形，以及颜色在业务上表示主信息、达标、提醒、风险还是辅助信息。颜色角色只表达语义，实际色值仍继承经过来源和哈希验证的客户品牌主题。四个及以上内容块至少采用两种有业务意义的视觉形式。`qualityPolicy.forbiddenOutputPhrases` 用于阻止“分页验收”“可编辑源文件”等内部测试或工作流话术进入成品。

付费级经营材料还必须通过决策深度验收：风险判断至少绑定容量、积压、周期、需求或工作量中的一项量化事实；行动必须只有一个最终负责人，并闭合里程碑、资源、依赖、门槛和升级规则。方案比较必须形成“证据—瓶颈—方案—资源—收益—验收指标”的因果闭环，至少给出三个可比较选项及各自收益、成本、风险和约束；来源未提供资源价格、到位时间或项目优先级时必须列为待确认项，不得伪造 ROI。经营复盘还要分别检查客户、产品、情景和不行动成本证据。来源已经提供这些事实时，内容计划不得静默遗漏；来源没有时必须返回明确人工确认点，不能编造市场份额、客户价值、情景数字、资源或里程碑。

表达验收同时覆盖中间阶段与最终 Office 读回文本：连续或中西文拼接标点、单独占一行的标点，以及“达到/提升至/降至”与后续数值被强制拆行，都必须阻断交付。PPT 稀疏豁免只允许封面，或确有来源资产、`visualForm=image` 且 `assetRefs` 非空的视觉附录；DiagramSpec、空容器或 appendix 标签本身不能豁免正文利用率。

完整交付包设置 `qualityPolicy.requirePaidGradeVisuals=true` 后，还必须满足页面级交付合同：

- `semanticColors` 完整说明 `primary / positive / warning / risk / neutral` 的业务含义，不能把同一种颜色同时用于增长和阻断。
- PPT 的 `slides` 为每页保存唯一且可见的业务结论、事实引用、视觉形式、信息层级和颜色角色；非封面页必须有证据，结论必须能从该页和派生 PDF 读回。
- 四页及以上的 PPT 至少使用三种视觉形式；封面和附录可以有意留白，业务内容页不得用 `allowSparse` 绕过稀疏版式检查。
- 真实 Shape、Chart、Table、Picture 与 Connector 回读必须证明业务内容页没有无效留白、卡片占领、主视觉过小或三页以上重复同一种构图签名；不能只凭计划声明“风险矩阵/趋势图”就通过。
- 非封面业务页的有效内容横向跨度必须覆盖至少 78% 画布，顶层标题字号不得低于 30pt；`comparison`、`timeline`、`composition` 必须分别回读到可比较区域、里程碑与连接线、或主焦点与对侧证据，而不是只靠文字标签冒充视觉形式。
- 自动检查不能识别所有审美缺陷。标题孤字、节奏僵硬、轮廓单调、视觉焦点含混等问题必须通过真实渲染后的人工逐页复核关闭；`paidGradeVisualVerified` 不得由自动门槛自行置真。
- 每个 Word、Excel、PPT 布局都必须绑定来源为 `brand` 的客户品牌约束。品牌约束缺失、页面结论不可见、业务页稀疏或表示形式重复时，状态直接为 `undeliverable`。

这组字段不是新生成轨，也不保存固定坐标或固定页序。LLMRouter 选择业务表达，OfficeCLI 根据现有标题、母版、内容量和可用画布自适应布局，OfficePDF 再从真实产物回读结论、证据、密度和 PDF 页面。

生成后先运行完整检查。仅对策略允许、能够确定性修复且不改变业务事实的问题执行修正；当前 Excel 打印区域、单页宽度与横竖向选择可自动修复并重新导出派生 PDF。每次修正必须记录动作并重新运行全部五维验收；仍有阻断问题时状态必须为 `undeliverable`，不得因为“尝试过修复”而提交。

## 修改客户旧文件

修改任务先运行 `project-plan` 和 `fidelity-snapshot`，再以 `baselineSourceId + editScript + editScriptSha256` 小范围修改，最后生成 `fidelity-diff`。质量策略设置 `fidelityPreservation=true` 后，每个可编辑 deliverable 都必须是基线修改，不能悄悄换成通用模板重建。`editScriptSha256` 防止同一路径的脚本内容被静默替换。

交付时说明：改了什么、保留了什么、哪些判断仍需人工确认。任何受保护结构意外减少都阻断原子提交。使用 `--force` 更新已有交付目录时保留 `<目录>.rollback`；运行 `project-rollback --out-dir <目录>` 可原子切换旧版和新版，不删除任一版本。
