# 统一智能图形

用户要求思维导图、流程图、关系图、架构图、时序图、时间线，或完整交付包中的复杂关系用图表达更清楚时读取。普通表格、单一事实和不需要关系表达的内容不要强行转成图。

## 唯一语义契约

`diagram-spec-v1.schema.json` 是所有图形的唯一语义结构：

- `type` 只选择流程、思维导图、关系、架构、时序或时间线。
- `communication` 绑定上层 CommunicationIntent 的受众、决策目标、核心主张、表达选择和单图节点预算，说明为什么画、给谁看、希望读者采取什么响应。
- `nodes / edges` 描述含义和关系，不含坐标、大小、OOXML 或 SVG。
- `facts` 把节点和关系绑定到 OfficeProject 中已经确认的本地事实，保留来源、位置和置信度。
- `placements` 决定同一张图进入 Word 正文或 PPT 指定页；`export` 可同时产生 SVG 和 PDF。

Mermaid 继续作为旧调用兼容输入，但不作为智能交付规划契约。不要按图形类型另建六套模型，也不要分别生成 Word、PPT 和 SVG 的节点关系。

## 两种可编辑渲染器

默认使用原生 `Shape + Connector`。它能忠实表达分支、循环、多父节点、边标签和任意关系，是思维导图、流程图、关系图、架构图、时序图和时间线的主路径。

只有用户明确要求“原生 SmartArt”，并且本机 OfficeCLI 已通过版本检查支持该能力时，才在请求中设置 `goal.nativeSmartArt=true`，并把对应 placement 设置为 `renderer=smartart`。服务端未看到这个能力声明时必须拒绝 SmartArt 计划且不得结算，以兼容旧版 Skill 和 Runtime。SmartArt 仍读取同一个 DiagramSpec，不允许模型拼 DiagramML/OOXML；本地运行组件把节点写入可编辑 SmartArt，并把完整边关系与事实引用保存在标准扩展点。当前原生 SmartArt 使用 Office 管理的列表布局，因此需要可见任意连线时必须继续用默认 Shape＋Connector，不能静默丢失关系。

修改含既有 SmartArt 的文件前先执行：

```powershell
officecli fidelity-snapshot <文件> --out <快照.json>
officecli smartart inspect <文件> --out <smartart.json> --json
```

普通 Word/PPT/Excel 修改必须完整保留原 SmartArt 的数据、布局、颜色、样式、图片和超链接部件。需要深度修改 SmartArt 的节点/关系时，先从读取结果确认目标 data part，再使用同一个 DiagramSpec 整体替换数据模型：

```powershell
officecli smartart update <文件> <data-part> --spec <diagram-spec.json> --json
```

不得让 Agent 直接编辑 SmartArt XML。更新后重新 `smartart inspect`，并执行 `fidelity-diff`；布局、颜色、样式和宿主框必须保留，节点关系必须与新 Spec 一致。

需要核对完整字段时读取 `references/examples/diagram-spec-architecture.json`；它是可执行示例，不是固定架构模板。

## 类型选择

- 有明确先后、条件和分支：流程图。
- 一个主题向多个层级展开：思维导图。
- 多方关联、依赖、影响或归属：关系图。
- 系统、部门、组件与边界：架构图。
- 参与者之间按时间交换消息：时序图。
- 里程碑、阶段或事件顺序：时间线。

图形类型由语义决定，不按用户是否说出“流程图”等关键词硬分类。无法从材料证明的节点不得假装带有事实来源；可以作为明确标记的说明节点，但不能引用不存在的 factId。

复杂内容不能缩成一张字很小的“海报图”。单个 DiagramSpec 最多 24 个节点，并且不得超过 CommunicationIntent 的 `maxNodesPerDiagram`；超过后按业务子系统、阶段或读者关心的问题拆成多张图，共享的背景节点继续引用同一 factId。PPT 中每张拆图必须使用不同幻灯片，Word 中按阅读顺序依次插入正文；不得把多张拆图叠在同一页。

用户修改了源材料时，先根据变化的 factId 找到受影响的 DiagramSpec。保持未受影响图形不动，受影响图形保持原 `diagramId` 并执行局部刷新：

```powershell
officecli diagram-refresh <文档.docx|演示.pptx> --spec <更新后的-diagram-spec.json> --theme <theme.json> --json
```

刷新必须保持图形所在段落或幻灯片、用户其它正文与非目标图形不变。原生 SmartArt 使用前述 `smartart update`，不要建立第二套语义更新轨。

## 执行与验收

完整交付包把 DiagramSpec 放入同一 OfficeProject。`project-execute` 会先用品牌主题进行确定性布局，再把同一 Spec 写成 Word/PPT 原生图形，按需导出 SVG/PDF；模型不接触任何文件格式内部结构。

交付必须同时满足：

- 图形类型符合材料语义；时间线不能分支，思维导图必须是一个闭合根层级，时序图必须存在参与者消息。
- Word/PPT 可正常打开；默认图形仍是可编辑 Shape＋Connector，显式 SmartArt 仍是可编辑原生 SmartArt。
- 回读可找到 `diagramId`、全部 `factRefs`、全部可见节点和连线标签；Word、PPT、SVG、PDF 的可见语义一致。
- 回读可找到 `intentId + representationChoiceId`，并证明受众、决策目标、核心主张和密度预算仍与 OfficeProject 中的 CommunicationIntent 一致。
- 原生 Connector 的起点和终点必须引用真实节点连接点，移动节点后连线仍跟随，不能只是坐标看起来相接。
- 既有 SmartArt 的数据、布局、颜色和样式部件没有在无关修改中减少。
- SVG 不含脚本或外部对象，身份与 Spec 一致。
- PDF 结构有效并能回读全部可见图形标签。
- 布局证据没有节点重叠、中文文字溢出或裁切，事实、节点、连线和宿主分组闭合，预计人工修复动作数为 0。
- Word/PPT/SVG/PDF 使用同一主题指纹、中文/西文字体与品牌色；Logo 留在宿主品牌模板中，不为每张图重复绘制，提供 Logo 的项目必须由品牌保真门禁证明其未丢失。
- 复杂图已按语义拆图而不是缩小字体；源材料变化只刷新关联 factId 的图形。
- 发布候选必须在 Microsoft Office 与 WPS 中分别打开、移动节点、另存并再次回读；未安装的应用记为 `not-run`，OpenXML 校验不能冒充真实应用测试。

任一项失败都视为整包未通过，不能只交付其中看起来正常的图片或 PDF。
