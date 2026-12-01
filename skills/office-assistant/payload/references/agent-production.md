# Agent 式 Office 长任务生产

完整交付包不再以“启动后等待最终结果”为运行方式。`agentProductionVersion=1` 时，前 11 个专业创作阶段必须在本次任务运行中逐个形成，不能先把整套结果写进 OfficeProject 再快速复核。`scripts/agent-production.py` 负责阶段顺序、真实事件、审阅暂停、哈希 checkpoint、失效重算和内容门禁；上层 AI 根据当前可见输入现场创建每个类型化阶段产物。`officepdf` 和 `officecli` 随后把制作、派生和验收状态继续投影到同一 Office Agent Progress Event v1。最终文件仍只有通过原子验收后才进入交付目录。

直接把内置样例、历史 OfficeProject 或一次模型调用返回的 11 个结果标记为 `completed` 不构成 Agent 式逐步创作。默认 `artifactSource=agent-created` 时，每个阶段还必须携带本次会话给出的 `sourceMaterialHash` 和晚于会话启动时间的 `createdAt`；跨材料、跨行业或会话前预写的产物会被拒绝。智能交付请求只接受 `agentProduction.provenance.creationMode=runtime_generated`，并校验 runId、输入哈希和 checkpoint 链哈希。规划服务必须原样保留这条已完成的创作链，不得在第二次调用中重写编辑结论。

内置快速体验明确使用 `--artifact-source fixture-replay`。它只证明事件、checkpoint、文件生成和验收链，事件与 provenance 都会标记为签名样例回放，不能用于宣称陌生材料创作已通过。正式盲测必须使用默认的 `agent-created`，且不得从内置示例复制阶段正文。

## 必须执行的逐步创作会话

```text
python scripts/agent-production.py start --project <intake-office-project.json> --work-dir <独立工作目录> --review-mode auto|review|high-risk-review [--artifact-source agent-created|fixture-replay]
python scripts/agent-production.py progress --work-dir <工作目录> --summary <当前真实进展> --completed-items <n> --total-items <n> --current-artifact <对象>
python scripts/agent-production.py commit --work-dir <工作目录> --artifact <当前阶段.json> [--risks <风险.json>]
python scripts/agent-production.py resume --work-dir <工作目录> --approve-checkpoint <checkpoint-id>
python scripts/agent-production.py invalidate --work-dir <工作目录> --stage <受影响的最早阶段>
python scripts/agent-production.py finalize --work-dir <工作目录> --out-project <用于智能规划的-office-project.json>
```

`start` 会立即发出第一个 `stage.started`。每次 `commit` 只接受当前阶段、校验类型和依赖、材料哈希与运行时创建时间，保存输入/配置/产物哈希，再立即启动下一阶段；上层 AI 在创建期间每 15～30 秒用 `progress` 报告文件、事实、候选或已完成事项。审阅暂停后必须用 `resume --approve-checkpoint`，不能在未确认时提交下一阶段。用户修改事实、结论、视觉方向或故事板时，从最早受影响阶段执行 `invalidate`；旧文件保留供审计，最终链只包含重新生成后的阶段及其下游。

开始前先运行 `scripts/verify-office-agent-blindbox.py --source-manifest references/three-industry-blindbox-reproduction.json`，核对公开材料、三行业、固定哈希、三种审阅模式和禁止 fixture/prewritten-stage 的约束。完成现场创作后，再运行 `scripts/verify-office-agent-blindbox.py --manifest <盲测结果清单.json> [--officepdf <绝对路径> --officecli <绝对路径>]`。结果清单至少包含三个不同行业，每个 case 指向不含预写 `agentProduction` 的输入项目、本次会话工作目录和最终项目；如包含交付目录，还会执行独立 `project-check`。验证器会拒绝重复材料哈希、跨行业相同阶段正文、会话前预写产物和 fixture 回放，输出可存档的黑盒回执。

`references/three-industry-blindbox-evidence.json` 保留上一轮 1.3.14 的三行业历史验收摘要，记录当时的来源哈希、阶段指纹、checkpoint 链、事件静默上限和独立交付检查结果；它不得冒充当前候选的新一轮运行证据。为避免“只有摘要、无法复跑”，包内另附 `references/three-industry-blindbox-reproduction.json` 与 `assets/blindbox/v1/materials/`：三组材料均为公开合成数据，不含真实客户内容，清单固定材料哈希、执行顺序和应保留的会话证据。复跑时必须使用 `artifact-source=agent-created`，由上层 Agent 在会话启动后现场创建 11 个阶段；清单不附预写阶段，也不得降级成 fixture replay。该证据明确区分技术验收、人工视觉审阅和 Office/WPS 实机验证，不能据此宣称付费级视觉已经通过。

## 真实阶段与阶段产物

完整项目依次形成：材料解析、事实编辑、业务编辑、决策编辑、结构编辑、表达编辑、执行编辑、专业内容稿、叙事脚本、视觉方向和页面故事板。前 11 个阶段的 `result.kind` 必须依次为 `material_analysis`、`fact_ledger`、`claim_map`、`decision_brief`、`narrative_map`、`copy_deck`、`action_contract`、`professional_content`、`narrative_script`、`art_direction`、`storyboard`。每一项都必须是 `completed`，包含用户可读 `summary`、稳定 `artifactId`、事实引用和上一阶段依赖。已证明主张没有事实、推荐方案不存在、行动缺少负责人/时间/资源/验收阈值、故事板页序断裂或依赖断开时，`project-validate` 必须拒绝执行。

类型合同不得退回任意 `result`、通用 `items` 或只含角色名称的提示词；阶段产物必须能被上层 AI 摘要展示，并能由后续门禁读取具体字段。

阶段产物是规划和审阅对象，不是最终 Office 文件。生产会话先把它们登记为带前序 checkpoint 哈希、审阅配置哈希和产物哈希的链式 checkpoint；`officepdf` 执行时再次验证运行时 provenance 并建立交付 checkpoint。文件制作继续写入目标目录同级的隔离工作目录。中断后只有哈希仍匹配的阶段和 deliverable 才能复用。

`officepdf project-impact <previous.json> <current.json>` 与带 `--previous-project` 的 `project-plan` 会返回 `affectedAgentStages`、`reusedAgentStages` 和 `agentStageReasons`。事实变化先命中引用该 fact 的阶段，再沿 `dependsOn` 传播到下游；来源、品牌、沟通意图和企业记忆分别从材料解析、视觉方向、决策编辑或业务编辑进入依赖闭包。上层 AI 必须复用 `reusedAgentStages`，不得把未受影响阶段重新描述为刚刚生成。

## 三种审阅模式

- `auto`：阶段成果对用户可见，但没有高风险阻断时自动继续。
- `review`：在专业内容稿、视觉方向和页面故事板三个 checkpoint 依次暂停。
- `high-risk-review`：只有 `agentProduction.risks[]` 中未解决的 high 风险，或阶段显式声明 `needsUserReview=true` 时暂停。

逐步创作脚本和交付 CLI 暂停都返回退出码 3、`review.required` 和 `checkpointId`，不会写入最终目录。创作阶段用 `resume --approve-checkpoint <id>`；文件执行阶段在原命令增加 `--approve-checkpoint <id>`。已确认节点写入现有 checkpoint，随后从下一节点继续。不要通过修改 completed 结果或删除风险来绕过审阅。

## 统一事件流

OfficeCLI 的 `schemas/agent-progress-event-v1.schema.json` 是事件协议权威。直接调用长任务时增加 `--events-jsonl --task-id <id>`；编排器也可以设置 `OFFICE_AGENT_EVENTS=1`。事件写入 stderr，最终命令回执仍写 stdout。

事件包括 `task.started`、`stage.started`、`stage.progress`、`stage.completed`、`artifact.ready`、`review.required`、`warning.detected`、`retry.started`、`checkpoint.saved`、`task.validating`、`task.completed`、`task.failed` 和 `task.resumed`。默认每 20 秒至少发送一次带当前产物、真实计数、阶段摘要和耗时的进度；不得推算百分比。

上层 AI 只向用户转述阶段、真实计数、阶段结论、下一步和审阅要求，不倾倒 JSONL。示例表达：

> 已完成业务编辑：识别出收入增长、毛利承压和客户集中度上升三个核心问题。下一步比较行动方案。

> PPT 已生成 12/12 页，正在真实渲染检查。第 8 页标签密度过高，系统正在重新构图，尚未进入最终交付目录。

## 长任务命令

```text
officepdf project-execute <office-project.json> --out-dir <目录> --events-jsonl --task-id <id> --review-mode auto|review|high-risk-review
officepdf project-execute <office-project.json> --out-dir <目录> --events-jsonl --task-id <id> --approve-checkpoint <id[,id...]>
officepdf project-check <office-project.json> --out-dir <目录> --events-jsonl --task-id <id>
officecli batch <file> --input <operations.json> --events-jsonl --task-id <id> --json
```

预计超过 20 秒的调用必须启用事件流。上层 AI 现场创作阶段也必须调用 `progress`；不能因为此时没有常驻 CLI 进程就保持静默。若旧运行组件没有事件能力，上层只能在 25 秒后说明当前子任务和已耗时，不能循环输出“仍在运行”。失败、自动重试、降级、恢复和审阅暂停必须立即呈现。

## 原生专业组件与信息设计图表

组件合同为 `professional-component-spec-v1.schema.json`。12 类组件是 `kpi-strip`、`actual-target-forecast`、`growth-contribution-waterfall`、`capacity-demand-gap`、`option-comparison`、`risk-probability-impact`、`decision-request`、`cost-of-inaction`、`milestone-timeline`、`owner-time-standard`、`dependency-graph`、`rag-status`。组件必须在 DOCX/XLSX/PPTX 中保持原生可编辑、稳定实例身份和 fact/claim/decision/action 绑定，并能独立 `read`、`update`；更新组件不得重建整页。

图表合同为 `information-chart-spec-v1.schema.json`。8 类图表是 `annotated-trend`、`actual-target-forecast`、`waterfall`、`supply-demand-gap`、`dumbbell-comparison`、`probability-impact-scatter`、`scenario-comparison`、`sensitivity-heatmap`。图表必须绑定 factRefs、claimRefs、单位和轴策略；非零轴必须说明理由。百分比用 `percentageInput=auto|fraction|points` 明确口径：`fraction` 的 `0.82` 表示 82%，`points` 的 `82` 表示 82%，`auto` 会自动归一化单一口径并拒绝混合输入。不满足原生图表条件时只能降级为诚实的原生表格并记录原因，禁止用截图冒充可编辑图表。

```text
officecli component list --json
officecli component describe <component-id> --json
officecli component insert|update <file> <component-spec.json> --events-jsonl --json
officecli component read <file> --json
officecli chart-spec list --json
officecli chart-spec apply <file> <chart-spec.json> --events-jsonl --json
officecli chart-spec read <file> --json
```

## PageSpec 差异化制作

故事板编译合同为 `professional-page-spec-v1.schema.json`。同一事实和叙事可以复用，但不得把同一布局复制到三种格式：WordComposer 形成连续阅读的章节、正文、证据和行动收束；ExcelComposer 形成可核算数据区、KPI、业务图表和决策/行动区；PowerPointComposer 形成一页一结论、单一主视觉、证据与行动明确分层的演示页面。

```text
officecli compose <file> <page-spec.json> --events-jsonl --json
```

每次编译后回读组件身份、图表系列/分类/单位、页面或章节数量，再执行真实 PDF 渲染和整包验收。CLI 命令成功不等于最终交付通过。
