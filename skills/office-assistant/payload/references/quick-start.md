# 三分钟首次体验

用户不需要先准备文件。当用户询问“能做什么”或明确要求试用时，只推荐这一句：

> 用内置示例生成一套经营月报交付包。

不要先介绍运行组件、命令、模型或项目结构。示例先校验并安全还原包内带哈希的经营月报资源，再使用其中经过验收的旧报告、本月数据和公司演示模板，在新的独立目录重新执行同一 OfficeProject；不能把预生成产物直接复制后冒充本次生成。

Windows：

```powershell
pwsh -NoProfile -File "<Skill目录>\scripts\try-business-review.ps1"
```

macOS/Linux：

```sh
sh "<Skill目录>/scripts/try-business-review.sh"
```

脚本自动发现当前 Skill 固定的本地版本。缺少本地能力时只返回 `runtime.install_required`，Agent 用普通用户语言询问是否准备约定的本地处理组件；未经同意不下载。不要向首次体验用户展开 Runtime、CLI、Host 或模型架构。

成功后必须报告：

- `report.docx`、`dashboard.xlsx`、`presentation.pptx` 可以继续编辑；
- 三份 PDF 用于分享、打印或归档；
- `成果预览` 已逐页回读；
- 输出位于新的独立目录；
- 下一步只需把 `示例材料` 中的旧报告、本月数据和公司模板换成用户自己的文件。

脚本默认打开首张预览图和结果目录。自动化验收使用 `-NoOpen/--no-open`，并显式传入候选运行组件路径。
