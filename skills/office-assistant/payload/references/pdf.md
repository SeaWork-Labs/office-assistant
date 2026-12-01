# PDF 交付与页面整理

仅在任务需要 PDF 时读取。面向用户描述结果和取舍，不主动展示运行组件名称。

## 固定原则

1. 从 Word、Excel 或 PowerPoint 生成 PDF 时，源文件和 PDF 使用同一内容版本。
2. 除非用户明确只要 PDF，否则保留并交付可编辑的 DOCX、XLSX 或 PPTX；不要把 PDF 变成无法继续修改的唯一文件。
3. 修改已有 PDF 时始终写入新文件，不原地覆盖输入文件。
4. 页面整理完成不等于交付完成；最终文件必须验证、回读并逐页渲染检查。

## 运行能力

先按 [运行与质量检查说明](execution-guide.md) 找到当前任务使用的 PDF 可执行文件，下文记作 `officepdf`。

```text
officepdf doctor --officecli <本 Skill 的 officecli 绝对路径>
officepdf export <source.docx|xlsx|pptx> --out <target.pdf> --officecli <本 Skill 的 officecli 绝对路径>
officepdf batch-export <source1> <source2> ... --out-dir <directory> --officecli <本 Skill 的 officecli 绝对路径>
officepdf merge --out <target.pdf> <one.pdf> <two.pdf> ...
officepdf split <input.pdf> --out-dir <directory> --span <每份页数>
officepdf extract <input.pdf> --out <target.pdf> --pages <页码或范围>
officepdf delete-pages <input.pdf> --out <target.pdf> --pages <页码或范围>
officepdf rotate <input.pdf> --out <target.pdf> --degrees <90|180|270|-90> --pages <可选页码>
officepdf reorder <input.pdf> --out <target.pdf> --pages <新的页码顺序>
officepdf watermark <input.pdf> --out <target.pdf> --text <文字>
officepdf page-numbers <input.pdf> --out <target.pdf>
officepdf header-footer <input.pdf> --out <target.pdf> --header <文字> --footer <文字>
officepdf images-to-pdf --out <target.pdf> <image1> <image2> ...
officepdf check <input.pdf> --out-dir <逐页渲染目录> --source <对应的可编辑源文件> --officecli <本 Skill 的 officecli 绝对路径>
officepdf form-list <input.pdf>
officepdf form-export <input.pdf> --out <fields.json>
officepdf form-fill <input.pdf> --data <fields.json> --out <filled.pdf>
officepdf form-multifill <input.pdf> --data <records.json|records.csv> --out-dir <directory> --mode <single|merge> [--force]
```

先运行 `officepdf --version` 与 `officepdf doctor`。`doctor` 中 `officeExportAvailable` 和 `renderInspectionAvailable` 必须为 `true`，才能承诺 Office 转 PDF 与逐页检查；页面整理只要求 `pageOperationsAvailable=true`。

## 单个与批量导出

- 单个导出写入新的 `.pdf` 路径，确认回执中的 `editableSourcePreserved=true`。
- Excel 导出的回执还必须包含 `semanticChecks.percentageDisplayText.passed=true`；缺少 `%` 等高风险显示文本时导出直接失败，不得交付旧 PDF。
- 批量导出前检查同名源文件是否会映射到同一个 PDF；运行组件会拒绝同名冲突，不要自行覆盖。
- Excel 导出会逐个工作表分页；长表仍需检查分页、重复表头和打印可读性。
- PowerPoint 按幻灯片尺寸导出；不要把全幅背景接触页面边缘误判为裁切。

## 页面级编辑

- 合并顺序以命令中的输入顺序为准。
- `extract` 保留选中的页；`delete-pages` 删除选中的页；`reorder` 的页码顺序就是新文件顺序。
- 旋转、拆分、合并和标记后都产生新文件。目标已存在而用户没有授权覆盖时停止。拆分回执使用 `outputs[]` 列出每个文件；不得把空的旧 `output` 字段当成没有产物，也不得只从目录名猜测结果。
- 水印、页眉页脚和页码支持中文；回执成功后仍需看渲染图确认文字实际出现。

## PDF 表单

- 先运行 `form-list` 确认输入确实包含 AcroForm 字段，再用 `form-export` 得到可填写的 JSON；不要根据页面视觉猜测字段名。
- 单份填写使用 `form-fill`，批量填写使用 `form-multifill`。批量输入可以是 JSON 或标准 CSV；CSV 中带逗号、百分号或货币符号的文本必须按 CSV 规范加引号，运行组件会按字段逐项回读，不能把逗号当成列表分隔符。
- 批量回执必须读取 `outputs[]`；CSV 批量模式还必须有 `semanticVerified=true`。缺少字段级语义回读、输出数量不符或任一字段值变化时，验证阶段整批失败；只有全部记录通过后才开始写入交付目录。
- CSV 只适合普通文本、单选、复选和明确的列表字段；图片等虚拟字段改用 JSON。多选列表在 CSV 中使用 JSON 字符串数组，避免用标点猜测边界。
- 填写结果会再次通过 PDF 结构验证；随后仍需运行 `check` 并逐页查看。没有 AcroForm 字段的扫描表格不属于“PDF 表单填写”，应先 OCR/结构化，再生成新的可编辑源文件和 PDF。
- Word 内容控件不会因普通 PDF 导出自动变成 AcroForm。需要“可填写 PDF”时必须在 OfficeProject 的 PDF 交付物加入 `fillable_pdf_fields`，并通过 `form-list` 回读到至少一个真实字段；否则即使页面外观看起来像表单也不得交付。

## 交付前验收

对最终 PDF 运行 `check`，读取 JSON 并检查：

- `passed=true`；
- `pageCount` 与预期一致；
- `blankPages` 为空；
- `contentTouchesEdgePages` 为空，或经逐页查看确认只是全幅背景；
- `unembeddedFontRisks` 为空；
- `pageSizes` 与任务要求一致，混合尺寸必须有明确理由；
- `renders` 中的每一页都已查看，没有文字裁切、异常换行、内容重叠、缺页、方向错误或不可读的小字。
- 对 Excel 导出的 PDF，`semanticChecks.percentageDisplayText.passed=true`；自动检查没有源 XLSX 时不能证明数值显示语义一致。

自动检查只能指出风险，不能代替逐页视觉确认。任何一项不满足都先修正源文件或页面操作，再重新生成和检查；不要把 `ok:true` 当作视觉质量已经合格。

## 失败处理

- 输入损坏、密码保护或格式不支持时返回明确失败，不创建“看似成功”的空 PDF。
- 缺少浏览器时可以继续合并、拆分等页面操作，但不能承诺 Office 转 PDF 和渲染检查。
- 安装或首次字体初始化失败时保留输入和已有输出，不绕过大小、哈希或字体校验。
