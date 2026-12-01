# 用户视觉资产与本地企业视觉记忆

## 目标

先理解并复用用户自己的图片，再考虑外部素材。旧 PPT、Word、Excel、PDF、网页材料和独立图片中的 Logo、产品图、业务截图、人物、案例照片及图标，都进入同一个 OfficeProject；不建立独立图片轨，也不把图片字节上传到智能规划服务。

## 本地摄取

运行 `scripts/prepare-materials.py` 时：

1. DOCX/XLSX/PPTX 通过 Office 结构读取器提取内嵌媒体及其包内位置。
2. MarkItDown 已保留的独立图片直接从原子回执读取，不扫描目录猜关系；网页快照和本地 HTML 进一步解析 `img/figure/figcaption`，为每张图保留图注和附近正文。
3. PDF 在有界限制内逐页提取嵌入图片并渲染全部页面；`occurrences` 记录精确页码、图注和页内附近正文。提取失败不阻断文本摄取，也不能伪报已取得图片。
4. 所有图片复制到 OfficeProject 内的 `视觉资产/原始`，同一 SHA-256 只保存一次。
5. `assetId=asset-<内容哈希前缀>`，因此同一图片在 Word、PPT、PDF 中保持同一身份；多处来源写入 `occurrences`。
6. Raster 图片由 `officepdf visual-asset-process` 读取像素，记录方向、背景、主体焦点、可放文字区域、清晰度和低分辨率风险，并生成非破坏性的 PNG 规范化副本与 1:1、4:3、16:9 裁切变体。
7. Logo、产品图等背景足够稳定时，生成边缘连通的透明主体及明/暗底版本；布局执行器依据页面底色选择 `preferredOnLight/preferredOnDark`，不会让用户或 Agent 手工换文件。
8. 网页远程图片只允许公开 HTTP(S)，每个重定向都重新校验地址，不携带 Cookie；数量、单图和累计字节均有限制。内网、回环、凭据 URL、非图片响应和超限内容只写诊断，不进入资产库。

原图永远保留。只有背景足够一致且检测到明显边框、截图窗口外框或外部留白时，规范化副本才应用对应确定性清理。主体抠图只删除从图像边缘连通的均匀背景，不用全图颜色键误删 Logo 镂空或产品浅色区域。常用比例裁切围绕检测到的主体焦点生成，不覆盖原图。色温调整必须带 `--confirmed-by-user`，避免擅自改变产品颜色和证据真实性。

## 分类与审批

每个资产同时记录：

- `role`：logo、product、team、screenshot、case_photo、icon、evidence、decorative 或 unknown。
- `assetClass`：brand_asset、business_media、historical_screenshot、evidence、decorative 或 unclassified。
- `approvalStatus`：candidate、approved 或 rejected。

文件名只能提供弱候选，不能单独成为正式分类依据。母版、页眉页脚等来源上下文可以识别 Logo 候选，但仍默认 `candidate`。历史截图不得冒充正式品牌资产；用户明确确认后，才可在本地设置 `approved` 并进入企业视觉记忆。

## 构图复用

进入交付阶段后设置：

```json
{
  "contentVisualEngineVersion": 1,
  "adaptiveCompositionVersion": 1,
  "visualAssetEngineVersion": 1
}
```

智能规划只接收去路径、无图片字节的安全摘要。产品、案例和图片内容块必须绑定真实 `assetRefs` 与 `assetPurpose`；同一图片在 Word/PPT/PDF 中继续使用同一资产 ID。布局必须尊重焦点、文字安全区、方向、密度和品牌，不允许把文字压到主体上，也不允许用装饰图替代业务证据。

生成完成后，本地动态构图执行器先读取目标文件的真实版面：PPT 读取页面尺寸和已有 Shape 占用，Word 读取章节段落锚点，Excel 读取工作表已用区域。它按主体比例、阅读顺序和密度预算选择安全区域；没有安全位置时返回拆页/拆图建议并阻止交付，不允许把图片覆盖在正文或数据上，也不允许无提示地缩成不可读缩略图。每次插入都写稳定 placementId 与 assetId 标记，回执位于 `.acceptance/visual/placements.json`。

本地质量引擎不是只核对计划：它逐个打开 DOCX/XLSX/PPTX，回读实际图片对象、位置、尺寸、锚点、所选变体和嵌入媒体哈希。PPT/Word 还会提取图片对象字节做逐对象哈希比对；Excel 在验证工作簿关系、稳定标记和包内媒体哈希后确认身份。每个布局声明的 `assetRefs` 必须在对应可编辑交付物中命中原图、规范化副本或已登记变体；缺失时返回 `quality.visual_asset_missing` 并阻断原子提交。PPT 还核对实际幻灯片、画布边界、图片宽高比、正文重叠和主体焦点遮挡；Word 用章节标题从派生 PDF 定位目标页。PDF 必须由该已验证的可编辑文件派生，再把所选图片与对应页和预计区域做像素级匹配；不能用“计划里写了图片”或“包里碰巧有一张图”冒充版面级复用。

## 长期企业视觉记忆

用户确认保留的 Logo 版本、产品图、照片、图标、裁切方式、封面、图表处理、摄影风格、禁用风格和最终构图，写入来源化、哈希绑定的本地 enterprise memory。图片字节进入独立于已签名 Skill 和单次项目的本地内容寻址视觉库；原图、规范化副本、裁切/明暗底变体、质量诊断和用户确认偏好一起保存。默认位置为用户配置目录下 `OfficeAssistant/visual-library/v1`，也可用 `OFFICE_ASSISTANT_DATA_DIR` 或 `--library-dir` 指定。晋升必须显式给出资产 ID 并带 `--confirmed-by-user`；候选、拒绝项和未经确认的历史截图不能自动写入。目录写入使用互斥锁和原子索引，复用前重新校验所有内容哈希。

```text
officepdf visual-library-promote <office-project.json> --asset <asset-id[,asset-id...]> --scope <适用范围> --confirmed-by-user
officepdf visual-library-list [--library-dir <绝对目录>]
officepdf visual-library-attach <intake-office-project.json> --asset <asset-id[,asset-id...]> --out <新-office-project.json>
```

`attach` 只把当前任务选中的已批准资产复制到项目的来源化目录并加入 `visualAssets/materialBundle`，不会把整个企业图库塞进一次规划。后续任务优先复用已批准内容；找不到合适资产时明确使用无图版式或请求用户提供，不从历史截图中擅自推断。

## 验收

- 原图、规范化副本及所有变体 SHA-256 都能回读，且路径位于 OfficeProject 内。
- 相同图片只存在一个 `assetId`，所有来源位置完整保留。
- 正式品牌资产与历史截图没有混用。
- 产品/案例页面引用真实用户资产，焦点和文字安全区不冲突；无安全区域时明确拆页而不是重叠。
- Word、Excel、PPT 的实际图片对象、锚点、变体和包内媒体能证明复用了计划中的同一资产；图片没有拉伸、越界或遮挡主体焦点，对应 PDF 来自已验证源文件并在目标页/目标区域匹配到该图片。
- 低清或不可读图片不得只尝试一次文字重排。执行器最多依次生成并真实写入三个候选：采用包内焦点裁切媒体的聚焦候选、恢复规范化原图的全宽证据候选、恢复规范化原图的独立附录区域候选；每个候选都重新渲染并独立回读，未通过者不能提交。
- 用户未确认的候选不会写入长期企业记忆。
