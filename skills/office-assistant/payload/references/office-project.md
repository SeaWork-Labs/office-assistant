# OfficeProject v1：完整交付包的唯一项目模型

只在一个任务包含多个相互关联的 Office/PDF 产物、批量套模板、跨文件事实一致性或结构化材料摄取时读取。普通单文件任务不需要建立项目。

## 单一事实来源

`references/office-project-v1.schema.json` 是项目清单的唯一公开结构。不要另建“智能计划清单”“批量清单”或“验收 observations 清单”。同一份 OfficeProject 贯穿：

```text
本地材料与结构化摘要
  → sources / materialBundle / facts
  → CommunicationIntent：受众、决策、主张、优先级、表达、密度、视觉方向、行动与人工确认
  → enterpriseMemory：有来源、哈希绑定的本地企业术语与长期约定
  → brand / templates / records
  → ContentVisualPlan：共享叙事、Word/Excel/PPT 自适应布局意图、内容块与修正策略
  → 智能交付计划补全 deliverables / diagrams / consistencyRules / evidenceChain / executionOrder
  → 本地确定性生成
  → 交付质量引擎独立回读与整包验收
```

- `sources` 保存本地来源、哈希及结构化章节/表格；`role` 区分基线、数据、模板、品牌参考、截图和普通材料，`useAsBaseline` 明确需要保真修改的旧 Office 文件。发送到智能交付服务时删除本地 `path` 与 `markdownPath`。
- `materialBundle` 是全部文件、文件夹、历史月份、网页、邮件和业务系统导出的统一材料索引。启用时设置 `goal.materialBundleVersion=1`，每个 source 恰好进入一个材料项；它只记录本地提取到的类型、角色、版本关系和置信度，不上传原文件。
- 材料刚摄取时使用 `goal.projectPhase=intake`，允许在尚未绑定模板或基线编辑前验证统一项目；智能计划落地并补齐可执行绑定后改为 `delivery`。Runtime 明确拒绝执行 intake 项目，不能把骨架误报为成品。
- `facts` 中每个共享事实只有一个 `authority`，并保留来源和置信度。金额、百分比、数量和日期使用 `valueType` 声明类型：`value` 保存可计算的原始值，`display` 保存最终可见文本（例如 `value=12480`、`display="12,480"`）。公式、图表和数值校验只读取原始值，正文、表格和模板合并优先使用显示值；不得把千分位逗号当作表格列分隔符。
- `communicationIntent` 是全部格式共享的沟通合同，结构见 `communication-intent-v1.schema.json`。新建完整交付包时必须提供；历史 OfficeProject 可省略以保持原有本地执行。它只能引用本项目已有 `factId`，不得把同一任务拆成 Word、Excel、PPT 各自独立的故事线。智能计划通过 deliverable 的 `communicationChoiceRefs` 绑定正文、表格和图表表达，通过 DiagramSpec 的 `communication` 绑定图形表达；每项选择及其声明的目标格式都必须被覆盖。
- `brand` 固定主题 ID、版本和本地定义文件；从客户旧文件继承品牌时还要绑定本地 `profile`、配置哈希和 `sourceRef`。
- `templates` 用 SHA-256 绑定模板；`records` 保存批量合并数据；同一模板可由多个 deliverable 绑定不同 record。
- PDF deliverable 必须通过 `derivedFrom` 指向可编辑源文件。
- `diagrams` 只保存统一 `DiagramSpec v1`、Word/PPT 原生插入位置、可选渲染器和 SVG/PDF 名称；不保存 OOXML、坐标或各格式独立图形计划。placement 默认 `renderer=shapes`，序列化时省略该默认值以兼容旧 Runtime；只有用户明确要求原生 SmartArt 且 `goal.nativeSmartArt=true` 时才设为 `smartart`。`goal.diagramPolicy=auto|required` 时必须同时声明 `diagramSpecVersion=1`，旧项目不声明这些字段即可保持原行为。
- 旧文件修改使用 `baselineSourceId + editScript`，不能同时绑定通用模板；基线来源也必须出现在该交付物的 `sourceRefs`。
- consistency endpoint 使用最多一个捕获组的正则表达式；验收时由运行组件直接读取产物，不接受调用方伪造的 observation 值。
- `evidenceChain` 把每个核心事实绑定到最终 claim、table、chart 或 DiagramSpec；图表还必须绑定真实 Office 对象路径，详见 `delivery-quality-engine.md`。
- `enterpriseMemory` 绑定本地企业记忆文件及哈希，只向规划层发送当前任务必要的来源化摘要，详见 `enterprise-memory.md`。
- `livingDocument` 保存稳定 lineage 和输入→产物依赖；相邻版本用 `project-impact` 得出影响闭包，详见 `living-documents.md`。
- `contentVisualPlan` 把一条共享叙事映射为 Word、Excel、PPT 的开放式布局意图和内容块。启用时同时设置 `goal.contentVisualEngineVersion=1` 与 `goal.qualityEngineVersion=1`，并在同一 CommunicationIntent 中提供 `visualDirection`，详见 `content-visual-engine.md`；它不保存固定布局骨架、OOXML 或绝对坐标。付费级交付还在同一对象内提供业务颜色语义和 PPT 逐页主张，逐页主张只声明结论、事实、层级与表达类型，具体构图继续由确定性运行组件适配客户母版和真实内容。
- `visualAssets` 保存用户材料中图片的稳定 `assetId`、来源、内容哈希、角色、资产类别、审批状态、焦点、文字安全区、质量诊断、非破坏性规范化副本及裁切/明暗底变体。相同内容只建一个资产，可通过 `occurrences` 关联多个 Word/PPT/PDF/网页来源位置、页码、图注和附近正文；本地路径和图片字节不进入智能规划。详见 `visual-assets.md`。
- `goal.adaptiveCompositionVersion=1` 只扩展同一个 ContentVisualPlan，要求构图使用五类真实信号；不创建第二套布局合同，也不为每种页面建立固定模板轨。

## 固定命令

```text
officepdf project-validate <office-project.json>
officepdf project-execute <office-project.json> --out-dir <交付目录> --officecli <绝对路径>
officepdf project-execute <当前版.json> --previous-project <上一版.json> --existing-dir <上一版交付目录> --out-dir <新版交付目录> --officecli <绝对路径>
officepdf project-execute <office-project.json> --out-dir <交付目录> --officecli <绝对路径> --restart=true
officepdf project-check <office-project.json> --out-dir <交付目录> --officecli <绝对路径> --render-dir <逐页渲染目录>
officepdf project-impact <上一版-office-project.json> <当前版-office-project.json>
officepdf enterprise-memory-validate <enterprise-memory.json>
officepdf visual-library-promote <office-project.json> --asset <asset-id[,asset-id...]> --scope <适用范围> --confirmed-by-user
officepdf visual-library-list
officepdf visual-library-attach <intake-office-project.json> --asset <asset-id[,asset-id...]> --out <新-office-project.json>
officepdf project-import-markitdown <markitdown-batch-receipt.json> --out <office-project.json>
officepdf theme-apply <document.docx|xlsx|pptx> --theme <theme.json> --officecli <绝对路径>
officecli brand-extract <品牌参考文件> --out <brand-profile.json> --theme-out <theme.json> --assets <本地资产目录> --id <品牌ID> --name <名称> --json
officecli fidelity-snapshot <旧文件> --out <快照.json> --json
officecli fidelity-diff <快照.json> <修改后文件> --out <变更清单.json> --json
officecli diagram <diagram-spec.json> --out <图形.svg> --theme <theme.json> --evidence-out <证据.json> --json
officepdf svg-to-pdf <图形.svg> --out <图形.pdf> --browser <浏览器路径>
python <Skill目录>/scripts/refine-delivery.py --manifest <候选清单.json> --output-dir <最终目录> --officepdf <绝对路径> --officecli <绝对路径> [--browser <绝对路径>]
```

`project-execute` 先在与目标目录同级的固定工作目录完成模板合并、主题应用、PDF 派生和整包验收；每个完成产物都写入带项目哈希与文件哈希的 checkpoint。进程中断后使用同一命令会校验并复用已完成产物，从失败点继续；checkpoint 不匹配或用户明确要求从头开始时才使用 `--restart=true`。只有全部通过才提交到最终目录并删除 checkpoint。目标目录已存在时默认拒绝，只有用户明确授权替换才使用 `--force`。

`agentProductionVersion=1` 时，OfficeProject 还必须包含 `agentProduction`，真实保存材料解析、六个编辑角色、专业内容稿、叙事脚本、视觉方向和故事板的结构化结果。执行、审阅、JSONL 事件和 stage checkpoint 规则见 `agent-production.md`。这些结果是可观察的中间产品，不是最终交付文件；最终目录仍只接受通过全部验收后的原子提交。

`project-check` 使用 `--out-dir` 指向 `project-execute` 的实际交付目录，不要求改写项目 JSON 中的相对路径。它直接从 DOCX/XLSX/PPTX 结构和 PDF 文本层提取规则值，同时验证文件哈希、可编辑结构、旧文件保真变更清单、PDF 结构、逐页渲染、空白页、裁切风险和字体风险。只有 `ok=true`、`verified=true` 且 `passed=true` 才能汇报整包通过；验收失败返回 `ok=false` 和非零退出码。

含图片的项目还会回读 DOCX/XLSX/PPTX 的实际图片对象、稳定 placementId、所选变体、锚点/坐标、媒体哈希、宽高比和与现有正文/数据区及主体焦点的关系，并在对应 PDF 目标页面和区域寻找实际渲染像素。含图形的项目还会回读 DOCX/PPTX 中的 `diagramId + factRefs`，验证独立 SVG 的身份与安全性、PDF 结构，以及布局证据中的事实闭合和节点重叠。付费级 PPT 还会按幻灯片顺序回读每页结论，并在派生 PDF 中再次核对；非封面业务页出现明显稀疏、结论缺失或页数不一致时阻止整个交付目录提交。

## MarkItDown 结构化入口

按 `material-intake.md` 自动判断复杂材料。内部让 MarkItDown 生成 Markdown 和 `markitdown-batch-receipt.json`，再运行 `project-import-markitdown`；用户无需知道或协调第二个 Skill。适配器只接收 `status=completed` 且 `outcome=committed` 的条目，重新验证源文件与 Markdown 是否仍存在并计算源 SHA-256；它从 Markdown 提取标题层级和表格摘要，并保留 Skill/Runtime 版本与回执路径作为来源证明。

导入结果只是可通过 `project-validate` 的项目骨架，不会把 Markdown 中的推断自动晋升为权威事实，也不能直接交给 `project-execute`。Agent 必须读回关键值、填写 facts 的 authority/provenance/confidence，再绑定真实主题定义、模板哈希和最终交付物。

## 失败边界

- 模板哈希变化、主题字段缺失、记录引用不存在、PDF 未从可编辑源派生、执行顺序不闭合或规则位置无法读回时，整包失败。
- 批量任务中的单项生成成功不代表交付成功；最终提交前任何错误都会阻止整个包落入交付目录。
- 智能服务只负责结构化规划；文件写入、公式与结构回读、PDF 渲染和一致性验收始终在本地完成。
