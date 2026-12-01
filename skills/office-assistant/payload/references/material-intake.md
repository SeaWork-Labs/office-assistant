# 统一材料入口

当用户提供 PDF、扫描件、图片、网页、邮件、压缩包或难以直接读取的旧文件时读取。Office 全能助手仍是唯一用户入口，不要求用户先安装、学习或手工协调第二个 Skill。

## 自动路由

1. 文件或文件夹都先经过数量、总大小和符号链接边界检查；默认每批最多 500 个文件、2 GiB，超限时分批，不无界遍历用户目录。
2. DOCX、XLSX、PPTX 通过 Skill 自身的 Office Runtime 读取结构与可见文字，再作为可编辑基线、数据或模板进入 OfficeProject。
3. CSV、TSV、JSON、TXT，以及数据库、ERP、CRM 导出，在本地提取表格、元数据和事实候选；文件名只用于分类提示，不能代替内容证据。
4. 有文本层的 PDF 先由包内 `officepdf semantic-extract` 直接读取，不安装第二个 Skill。扫描 PDF、图片、网页、邮件、电子书、压缩包或旧 Office 格式确实需要 OCR/结构化时，才内部使用已安装的 MarkItDown 转换入口；用户只看到“正在整理材料”。
5. MarkItDown 不可用时，不让用户自己研究两个 Skill。只说明扫描/OCR 等当前材料需要额外的本地解析能力，并在取得同意后按当前 Agent 的标准 Skill 安装流程准备；普通 Office 文件和文本型 PDF 继续处理，不受影响。
6. 将完成且原子提交的 `markitdown-batch-receipt.json` 交给 `officepdf project-import-markitdown`，导入同一个 OfficeProject；不得另建第二套材料计划或智能交付清单。
7. 对 DOCX/XLSX/PPTX 使用本机 Office 结构读取器提取内嵌媒体；独立图片复用 MarkItDown 回执中的本地副本；PDF 在有界限制内逐页提取嵌入图片并渲染每一页，记录页码、图注和页内附近正文。网页和本地 HTML 解析 `img/figure/figcaption`，相对图片留在本机，远程图片逐跳校验公开 HTTP(S) 地址、类型、数量和字节上限，不携带登录态。全部写入同一 `visualAssets`，同内容按 SHA-256 去重并以稳定 `assetId` 关联多处 `occurrences`。
8. 图片只在本机生成原始副本、非破坏性规范化副本、常用比例裁切和明暗底色变体。边框、多余留白及可确定识别的截图窗口外框可以清理；主体抠图只移除与画布边缘连通的均匀背景，避免误删主体内部同色区域。焦点、文字安全区、方向、清晰度、分辨率和背景作为布局依据。色温调整必须经用户明确确认；不能可靠判断时保留 `unknown/candidate`，不得凭文件名把历史截图升级为正式品牌资产。
9. 无论是否需要复杂解析，都生成 `materialBundleVersion=1` 的统一材料索引；每个 source 恰好绑定一个材料项，并记录角色、版本/期间、真实已提取内容类型和置信度。只有元数据的文件不能伪装成已经读到正文。
10. 每个声称已经提取正文或表格的材料，必须把有来源位置和置信度的 `sections` / `tables` 摘要写回 OfficeProject；仅写一个本地 Markdown 路径不算进入规划。发起智能交付前必须用包内请求构建器去除路径、原文和图片字节，并验证这些摘要仍然完整。

确定性入口：

```text
python <Skill目录>/scripts/prepare-materials.py --output-dir <新目录> --officepdf <绝对路径> --officecli <绝对路径> <文件或文件夹...>
```

入口先用包内 PDF Runtime 检查 PDF 文本层，用 Office Runtime 读取可编辑文件结构，再按需定位同一 Agent skills 目录中的 OCR/结构化能力。没有复杂材料时也返回 `route=direct-office`、唯一 `project` 和本地“材料索引”；复杂材料成功后返回 `route=structured-local` 和同样的唯一 `project` 路径。此时项目明确标记为 `goal.projectPhase=intake`：可以验证和送入规划，但在补齐模板/基线编辑、交付物与验收合同并切换为 `delivery` 前不能执行。存在图片时 intake 只设置 `visualAssetEngineVersion=1`；进入 delivery 后再设置 `contentVisualEngineVersion=1`，需要动态构图时同时设置 `adaptiveCompositionVersion=1`。更新可用、解析未完成或回执未原子提交时停止，不生成伪成功项目。可用 `--max-files`、`--max-total-bytes` 缩小每批边界。

送入智能规划前固定运行：

```text
python <Skill目录>/scripts/build-smart-delivery-request.py --project <office-project.json> --out <请求.json> --model auto
```

该入口只保留项目目标、来源化章节/表格摘要、已确认事实、主题版本、模板哈希和去路径的图片元数据；拒绝缺少摘要却声称已提取正文/表格的材料，并确保请求不含 `path`、`markdownPath`、`definition`、图片字节或原文件字节。

## 权威边界

Markdown 中的标题、段落和表格只是有来源与置信度的材料摘要。金额、百分比、日期、客户名称和承诺等关键值必须由 Agent 回看原始位置后，才能写入 `facts` 并指定唯一 `authority`。OCR、音频转写或网页内容不能自动覆盖 Excel、数据库导出或用户明确确认的结构化事实。

需要从材料生成图形时，节点和边只能引用已经进入 `facts` 的事实，并保留 `sourceId / locator / confidence`；不能把 OCR 猜测或无来源的模型常识伪装成事实引用。MarkItDown 负责本地材料结构化，LLMRouter 负责语义规划，OfficeCLI 负责统一布局与可编辑图形，职责不能合并成第二套材料或图形轨道。

原文件、页面图像和本地路径不发送给智能交付服务；只发送去路径后的结构化章节、表格摘要、已确认事实和必要来源证明。最终 DOCX、XLSX、PPTX、PDF 仍由本地组件生成并进行跨文件一致性和视觉验收。
