# 智能交付执行契约

仅在一个任务需要完整交付包或跨文件一致性时读取。普通单文件创建、修改、读取、转换和检查继续完全在本地完成，不调用智能交付，也不消耗额度。

## 自动判定

满足任一条件时使用智能交付：

- 同时生成两种以上相互关联的可编辑文件，或可编辑源文件与 PDF 成套交付。
- Word、Excel、PowerPoint、PDF 之间必须保持数值、日期、名称、图表来源或叙述一致。
- 需要综合两份以上材料形成统一报告、表格和演示文稿。
- 用户明确要求“完整交付包”或“智能交付”。

只有一个目标文件、没有跨文件一致性、无需综合多份材料时，直接使用本地能力。不得为了使用模型而把普通任务升级成智能交付。

## 数据最小化

智能交付使用本地提取的结构化摘要，不上传原文件。请求固定包含：

- 原文件 SHA-256、格式、标题和页/表/幻灯片数量。
- 必要的章节摘要、表格列与行数、带来源位置和置信度的关键事实。
- 用户目标、目标格式、品牌保留和一致性要求。

请求不得包含原文件字节、Base64、ZIP/XML 内容、数据 URL、临时下载地址或整页无筛选正文。先通过本地读取命令提取最小摘要，再让用户看到用途、预计费用、最高预算和“原文件不上传”的说明。

先按 `office-project.md` 建立并验证 OfficeProject v1，并按 `communication-intent.md` 把唯一 CommunicationIntent 写入同一项目。发往智能交付服务的是同一个项目模型的最小摘要：删除来源和模板的本地路径、结构化材料路径、主题定义路径以及批量记录正文，只保留项目目标、CommunicationIntent、来源摘要、权威事实、主题版本、模板哈希和记录数量。不得再维护一份平行的 intent/sources 请求。固定使用 `scripts/build-smart-delivery-request.py` 从本地项目构建请求；不能由 Agent 手工复制字段或绕过材料摘要完整性检查。

结构化请求使用下面的固定形状。`authority` 和 `provenance` 必须能回到本地来源；`sha256` 只用于绑定摘要来源：

```json
{
  "schemaVersion": 1,
  "model": "auto",
  "project": {
    "projectId": "monthly-review",
    "title": "月度经营复盘",
    "locale": "zh-CN",
    "revision": "1",
    "goal": {
      "instruction": "把经营数据整理为报告、数据表和汇报材料，保持关键指标一致。",
      "targetFormats": ["docx", "xlsx", "pptx", "pdf"],
      "needsCrossFileConsistency": true,
      "consolidateSources": true,
      "preserveBrand": true,
      "forceSmartDelivery": false,
      "deliveryScenario": "business_review",
      "modifyExisting": true,
      "diagramSpecVersion": 1,
      "diagramPolicy": "auto"
    },
    "sources": [
      {"sourceId":"prior-report","sha256":"<64 位小写 SHA-256>","format":"docx","title":"上月经营报告","sections":[{"heading":"经营摘要","summary":"上月收入、毛利率和重点行动。","location":"document:visible-text","confidence":1}],"tables":[],"role":"baseline","useAsBaseline":true},
      {"sourceId":"monthly-data","sha256":"<64 位小写 SHA-256>","format":"xlsx","title":"月度经营数据","sheetCount":3,"sections":[{"heading":"经营汇总","summary":"本月关键指标与预算偏差。","location":"sheet:经营汇总","confidence":1}],"tables":[{"name":"经营汇总","location":"sheet:经营汇总","columns":["指标","本月","预算"],"rowCount":12,"summary":"关键指标、实际值与预算。","confidence":1}],"role":"data","useAsBaseline":false}
    ],
    "facts": [{"factId":"gross-margin","key":"gross-margin","value":0.35,"unit":"ratio","authority":"monthly-data:经营汇总!F12","provenance":"monthly-data","confidence":1}],
    "brand": {"themeId":"company-local","version":"1","profileSha256":"<64 位小写 SHA-256>","sourceRef":"prior-report","evidence":["theme-colors","fonts","headers-footers"]},
    "templates": [{"templateId":"report-template","format":"docx","sha256":"<64 位小写 SHA-256>"}],
    "recordCount": 0
  },
  "privacy": {"summarySchemaVersion": 1, "rawFilesUploaded": false},
  "maxOutputTokens": 16384
}
```

不得猜测位置或置信度；无法从本地文件读回的事实不要放入请求。所有 ID 在同一项目内唯一，且只使用小写字母开头的字母、数字、点、下划线或连字符。

共享账号组件在报价前读取当前账号可用模型，只在可用、允许默认选择的文本模型中选择；优先使用服务端当前默认的 `deepseek-v4-flash`。用户显式指定模型时也必须先确认仍可用。不得把模型名永久写死成一条绕过发现的兼容轨。

## 授权和执行

Windows 使用包内 `scripts/smart-delivery.ps1`。脚本只调用中立的共享账号可执行组件，不再复制凭据、设备 UUID、账号切换或 Key 刷新逻辑。CAD、SOLIDWORKS 和 Office 因此复用同一个设备 UUID 与服务器当前账号，但各自持有可单独撤销和审计的托管 Key；Office 不读取另外两个客户端的原始 Key，也不把 Key 写进聊天、参数回执或普通文件。Office 本地能力保持独立，不依赖智能交付服务。

第一次需要智能交付且共享账号组件尚未安装时，先按 `execution-guide.md` 请求用户同意安装 `account` 运行组件。普通 Office/PDF 任务不安装、不调用它。当前智能交付账号入口仅支持 Windows x64；其他平台继续使用完整的本地 Office/PDF 能力，不伪装成已具备云端智能交付。

用户只需面对四个账号动作：

- 当前账号：`-Operation Account`，显示脱敏账号、余额和试用状态。
- 登录或切换账号：`-Operation Login`，自动打开浏览器，确认后命令自动完成。
- 高级设置中的自定义 Key：沿用普通 API Key 显式覆盖机制，不自动跟随设备账号，且不得从聊天参数录入。
- 退出账号：`-Operation Logout`，回到本机设备试用账号。

1. 运行 `python <Skill目录>/scripts/build-smart-delivery-request.py --project <office-project.json> --out <请求.json> --model auto`，将通过数据最小化检查的结构化请求写入任务临时目录；任务结束后按 Agent 的临时文件规则清理。
2. 请求报价：

   ```powershell
   pwsh -NoProfile -File "<Skill目录>\scripts\smart-delivery.ps1" -Operation Quote -RequestPath "<请求.json>"
   ```

3. `mode=local` 时回到普通本地处理，不再请求授权。`mode=smart_delivery` 时向用户显示 `purpose`、`reasons`、`estimatedCostCny`、`maximumCostCny` 和隐私说明。不得在用户确认前调用计划接口。
4. 用户确认后使用原请求、报价令牌和原最高预算：

   ```powershell
   pwsh -NoProfile -File "<Skill目录>\scripts\smart-delivery.ps1" -Operation Plan -RequestPath "<请求.json>" -QuoteToken "<报价令牌>" -BudgetLimitCny <最高预算> -ConfirmedByUser
   ```

5. 402 回执带钱包入口时只向用户提供该入口，不自动打开、不自动重试。用户充值后重新报价并再次确认。
6. 计划回执必须有签名、计划哈希和非空 usage。请求校验失败、服务 5xx、`billed:false` 或没有有效计划时停止，不生成“已完成”结论。

完整付费顺序必须保持为：模型发现 → 报价 → 展示用途、预计费用和预算上限 → 用户确认 → 生成计划 → 服务端权威验收计划 → 仅有效计划结算。结算后的签名计划再进入本地确定性生成和交付验收；本地失败不能伪装成已交付，并应保留签名计划供安全重试，但不会重复请求或重复结算同一计划。请求字段错误应读取服务返回的安全字段路径和修改建议；校验失败、平台 5xx 或未产生可验收计划时不得结算。

## 完整交付包

计划中的每个 PDF 必须由一个可编辑 DOCX、XLSX 或 PPTX 派生。先按 `executionOrder` 生成可编辑文件，再生成 PDF；`authority` 是一个共享事实的唯一主数据位置，所有 `consumers` 必须由该值派生，不能分别让模型自由改写。

图形规划使用同一个可选 `diagrams` 字段。只有请求协商 `diagramSpecVersion=1` 时服务端才允许返回；CommunicationIntent 已选择 `representation=diagram` 时必须返回对应 `diagramId`，否则 `diagramPolicy=auto` 才允许不返回。正文、表格和图表选择由 deliverable 的 `communicationChoiceRefs` 绑定，选择声明的每个目标格式都必须被实际交付物覆盖。默认渲染器是可编辑 Shape＋Connector，且默认字段不会写入计划，保持旧 Runtime 兼容。只有用户明确要求原生 SmartArt 且客户端声明 `nativeSmartArt=true` 时，服务端才允许返回 `renderer=smartart`；未协商就返回时必须在结算前拒绝。模型只选择图形类型、节点关系和已有事实引用，不生成 OOXML、SVG、坐标或尺寸；每个新 DiagramSpec 还必须绑定 CommunicationIntent 中的受众、决策目标、核心主张、表达选择和节点密度预算。任一绑定、事实来源、插入目标或能力版本不一致时，计划在结算前被拒绝。旧版 Skill 不声明图形能力时，服务端不会在计划中增加空字段或改变原有执行契约。

新版完整交付包可独立协商 `materialBundleVersion=1`、`qualityEngineVersion=1`、`contentVisualEngineVersion=1`、`livingDocumentVersion=1` 和 `enterpriseMemoryVersion=1`。只有明确协商后，计划才能增加对应字段；内容与视觉引擎必须同时有 CommunicationIntent 和质量引擎。服务端确定性补入质量策略和活文档依赖图。旧版客户端未声明时，响应必须省略这些字段。材料包与企业记忆只发送当前任务必要的来源化摘要；本地 definition 路径、完整文件和资产字节不进入请求。

把签名计划补入原 OfficeProject 的 `deliverables / diagrams / contentVisualPlan / consistencyRules / evidenceChain / livingDocument / qualityPolicy / executionOrder`，模板、记录、材料原文、企业记忆 definition 和本地路径仍由本地项目掌握。使用同一项目清单执行和检查：

在构建智能交付请求前，必须先完成 `references/agent-production.md` 的运行时逐步创作会话。`scripts/build-smart-delivery-request.py` 会拒绝缺少 `runtime_generated` provenance 的 `agentProductionVersion=1` 项目；规划调用只消费并原样保留这条创作链，不能再生成一套不同的编辑结果。

当计划中的可编辑交付物含 `baselineSourceId` 时，只允许它引用原 OfficeProject 中已声明且标记为基线的本地来源，并绑定经过审查的本地 `editScript`；模型不能生成任意文件路径或直接操作用户文件。旧文件修改还必须产生保真变更清单。

```text
officepdf project-validate <office-project.json>
officepdf project-execute <office-project.json> --out-dir <交付目录> --officecli <绝对路径>
officepdf project-check <已完成的-office-project.json> --out-dir <交付目录> --officecli <绝对路径> --render-dir <逐页渲染目录>
```

运行组件直接读取 DOCX/XLSX/PPTX 结构和 PDF 文本，不接受 Agent 填写的 observation 值。`project-execute` 必须返回 `ok=true`、`committed=true` 且 `passed=true`；随后独立运行的 `project-check` 必须返回 `ok=true`、`verified=true` 且 `passed=true`，才能交付整个包。任一 error 级一致性问题、模板哈希漂移、可编辑源无法打开或 PDF 缺少渲染回读，都视为整包未通过；不得只挑成功文件交付。warning 可在不改变事实的前提下随交付说明呈现。
