# 运行与质量检查说明

仅在开始实际文件操作时读取。本文件保存执行所需的技术细节；面向普通用户介绍能力时，不主动展示运行组件名称、命令或平台架构。

## 固定执行顺序

1. 从实际加载的 `SKILL.md` 定位 Skill 目录，不假设固定安装位置。
2. 本次会话首次使用本 Skill 时，分别检查 Office 与 PDF 本地能力的版本；Windows 下只有任务需要智能交付时，才额外检查共享账号组件。同一会话后续任务不重复检查。检查只读取 SkillHub 与 Hub 的公开元数据，不下载、不安装、不改文件；遇到 503 等暂时故障后继续使用已验证版本，不在同一会话反复请求。
3. 如果发现 Skill 或任一本地能力有新版，合并成一次升级说明；只有用户明确同意后才升级。检查暂时失败时，已验证的本地版本可以继续使用，但不能声称“已是最新版”。
4. 创建、读取或修改 DOCX、XLSX、PPTX 时需要 `officecli`；生成、整理或检查 PDF 时需要 `officepdf`；Office 转 PDF 同时需要两者。
5. 默认只使用当前用户专用的 `~/.skillhub/runtimes/office-assistant/<runtime-id>/<version>/<platform>/` 版本化可执行文件，避免误用 `PATH` 中的另一份全局版本，也避免安装运行组件后改变已签名 Skill 目录。只有用户在高级设置中明确指定自定义路径时才使用外部可执行文件。包内清单对应版本未安装时，说明版本、大小和来源，征得用户明确同意后运行包内安装脚本。不要直连代码托管站点，不要修改系统 PATH。
6. 根据文件类型和任务读取对应的格式与专项参考。新建时只创建用户指定的目标；编辑时先读目标文件结构和关键内容。目标已存在而用户没有授权覆盖时停止并报告冲突。
7. 修改尽量使用小批次并在每次写入后读回关键结构。失败回执可能包含部分副作用；先检查当前文件，不能盲目重放整批。若顶层回执包含 `atomicRolledBack:true`，则所有子项都视为未提交，即使某些子项记录了 `success:true`，也不得向用户报告为成功产物。
8. 交付前执行格式验证、结构读取和渲染检查。PDF 还必须逐页查看渲染图；`ok:true` 不能代替视觉验收。完整交付包同时核对每页业务结论、表示形式、信息层级、颜色语义和事实引用；业务内容页稀疏、结论不可见或跨格式不一致时不得交付。
9. 多文件完整交付包读取 `smart-delivery.md`。普通任务不得调用智能交付；智能交付必须先报价、显示预算并取得用户确认，且只发送本地提取的最小结构化摘要。

含用户图片时，先按 `visual-assets.md` 生成稳定资产 ID、来源语境、质量诊断和可用变体。跨任务复用只能从持久视觉库显式选择并附加到 intake OfficeProject；未经用户确认不得晋升候选，色温调整也必须单独确认。`project-execute` 会读取真实 Word/PPT/Excel 版面并按背景选择图片变体；`project-check` 会回读对象、宽高比、焦点遮挡、目标页与对应 PDF 像素。Agent 不自行猜坐标，也不以图片已进入压缩包替代版面验收。

## 更新检查

Windows：

```powershell
pwsh -NoProfile -File "<Skill目录>\scripts\check-update.ps1" -Runtime office
pwsh -NoProfile -File "<Skill目录>\scripts\check-update.ps1" -Runtime pdf
# 仅在本次任务需要智能交付时
pwsh -NoProfile -File "<Skill目录>\scripts\check-update.ps1" -Runtime account
```

macOS/Linux：

```sh
sh "<Skill目录>/scripts/check-update.sh" --runtime office
sh "<Skill目录>/scripts/check-update.sh" --runtime pdf
```

脚本会从当前用户专用的 SkillHub Runtime 目录自动发现对应可执行文件；只有用户在高级设置中显式指定自定义版本时，才传 `-ExecutablePath/--executable`。可用 `SKILLHUB_RUNTIME_ROOT` 指定 Skill 目录之外的绝对 Runtime 根目录；脚本会拒绝把运行文件写回已签名 Skill 目录。公开元数据请求最多尝试 3 次，并区分可稍后重试的 `update.network_temporary` 与不可盲目重试的 `update.metadata_invalid`。两个脚本回执合并判断。任一 `skillUpdateAvailable` 或 `runtimeUpdateAvailable` 为 `true` 时，只提出一次清晰升级请求；用户拒绝后继续本任务，不重复提醒。`ok:false` 时优先转述 `userMessage` 和 `nextAction`，技术细节只在排障时显示。

## 安装或升级本地能力

运行组件来自 Hub 公开资源社区，匿名可下载；包内清单固定当前已验收版本及八个平台的大小和 SHA-256。安装器会先校验并还原三份包内可编辑模板，再验证 Hub 解析结果、下载域名、文件大小和哈希，并写入 Skill 自身的版本目录，不覆盖旧版本。成功回执中的 `templateDirectory` 是模板唯一可信路径。

Windows：

```powershell
pwsh -NoProfile -File "<Skill目录>\scripts\install-runtime.ps1" -ConfirmedByUser -Runtime office -Version <用户同意的版本>
pwsh -NoProfile -File "<Skill目录>\scripts\install-runtime.ps1" -ConfirmedByUser -Runtime pdf -Version <用户同意的版本>
# 仅在 Windows 智能交付需要共享账号组件时
pwsh -NoProfile -File "<Skill目录>\scripts\install-runtime.ps1" -ConfirmedByUser -Runtime account -Version <用户同意的版本>
```

macOS/Linux：

```sh
sh "<Skill目录>/scripts/install-runtime.sh" --confirmed-by-user --runtime office --version <用户同意的版本>
sh "<Skill目录>/scripts/install-runtime.sh" --confirmed-by-user --runtime pdf --version <用户同意的版本>
```

只有安装回执给出 `ok:true`、`templateDirectory` 下三份模板存在且新路径执行 `--version` 返回预期版本后，才把这些绝对路径用于当前任务。缺少确认参数时回执会返回 `runtime.confirmation_required`；这不是网络故障，应在已经获得用户同意后补充 `-ConfirmedByUser/-Runtime/-Version` 或对应的 shell 参数。不要自行调用管理员权限、写系统目录、替换正在使用的文件或把可执行文件嵌入 Skill ZIP。

`skillhub upgrade` 的退出状态、实际安装目录和版本元数据必须同时核对。若旧版 SkillHub CLI 因带命名空间的临时 ZIP 路径不存在而报 `No such file or directory`，保留当前可用版本，不把失败回执描述为升级成功；用户已经明确同意升级时，可改用同一官方源执行 `skillhub install office-assistant --namespace org-qu1qhx78 --force --dir <当前 Agent 的 skills 目录>`，随后重新核对签名、内容哈希和版本。该回退只绕过 CLI 的临时路径缺陷，不放宽包签名、来源或版本检查。

## Office 调用契约

调用形式固定为：

```text
officecli <operation> <args...>
```

终端里不要依赖系统 PATH 上同名但可能过期的命令。Windows 使用 `pwsh -NoProfile -File <Skill目录>/scripts/run-runtime.ps1 -Runtime office <operation> <args...>`，macOS/Linux 使用 `<Skill目录>/scripts/run-runtime.sh --runtime office <operation> <args...>`；这两个入口只解析并运行当前 Skill 清单固定的版本。PDF 命令把 `office` 改为 `pdf`。直接执行 PATH 命令前必须比较 `--version` 与包内清单，不一致时停止并提示版本割裂。

批处理通过标准输入传入 JSON 数组：顶层 `operation="batch"`，参数为 `[目标文件,"--stop-on-error"]`；数组项使用 `command` 和 `props`。先运行 `officecli help` 或对应元素帮助确认当前版本语法，不猜属性名。

创建、读取、修改和检查都通过公开 CLI 完成，不调用 Word、Excel 或 PowerPoint COM。structured receipt 是执行事实，写入后仍需读回验证。

Word/PPT 表格中只要单元格可能包含逗号、分号或换行，就使用 `dataJson` 传递二维数组；单元格可直接是标量，也可为 `{ "value": <原始值>, "display": <显示文本> }`。旧 `data` 只适合无歧义的简单分隔文本；行列数不一致时命令必须失败并建议改用 `dataJson`，不得补空列后继续生成。

## 图形调用契约

思维导图、流程图、关系图、架构图、时序图和时间线统一使用 `references/diagram-spec-v1.schema.json`。模型与 Agent 不得拼接 OOXML 或给出布局坐标。先验证并渲染一次共享 Spec：

```text
officecli diagram <diagram-spec.json> --out <图形.svg> --theme <theme.json> --evidence-out <证据.json> --json
officecli add <文档.docx> /body --type diagram --prop spec=<diagram-spec.json> --prop themeFile=<theme.json> --json
officecli add <演示.pptx> /slide[1] --type diagram --prop spec=<diagram-spec.json> --prop themeFile=<theme.json> --json
officepdf svg-to-pdf <图形.svg> --out <图形.pdf> --browser <浏览器路径>
```

完整交付包优先把同一 Spec 写入 OfficeProject 的 `diagrams`，由 `project-execute` 统一插入、导出和原子验收；不要分别维护 Word、PPT、SVG 三份节点关系。Mermaid 仅是 OfficeCLI 的兼容输入，不是智能交付的主契约。

源事实变化后只刷新引用了变化 factId 的图形，并保持稳定 `diagramId`：

```powershell
officecli diagram-refresh <文档.docx|演示.pptx> --spec <更新后的-diagram-spec.json> --theme <theme.json> --json
```

单图超过 24 节点时必须在规划层按业务语义拆成多张 DiagramSpec；PPT 拆图放到不同幻灯片，Word 按阅读顺序写入正文。执行完成后 `project-check` 必须回读并比较 Word、PPT、SVG、PDF 中的全部节点和连线标签、连接点引用、主题指纹、重叠/裁切证据与人工修复动作数。

## PDF 调用契约

PDF 命令、输入输出约束和逐页验收见 [PDF 交付与页面整理](pdf.md)。所有编辑操作写新文件；每次 `doctor`、Office 导出和带源文件的检查都显式传入本 Skill 安装的 `--officecli <绝对路径>`。Office 转 PDF 回执必须包含 `editableSourcePreserved=true`；Excel 还必须通过百分比显示文本语义检查。`check` 的自动风险项与逐页渲染图要一起判断。

复杂文件中不受当前 schema 支持的宏、ActiveX、第三方插件或专有对象可能只能保留、不能安全编辑。最终质量以源文件与 PDF 的回读、验证和渲染证据为准，不以“命令执行成功”代替验收。
