# Word（DOCX）工作流

## 适用任务

报告、方案、信函、备忘录、合同草稿、会议纪要、带表格的说明文档，以及既有 DOCX 的结构化读取和修改。学术论文或可填写表单还要分别读取对应专项参考。

## 新建

1. `officecli create <file.docx>`。
2. 用 batch 按阅读顺序添加 Title、Heading 1/2、正文、列表和表格；中文正文通常 10.5–12pt，标题层级保持明显差异。
3. 页面设置先用 `officecli help docx section` 确认当前 schema，再在根路径设置纸张、边距和样式。
4. 页眉页脚若已有 part，先 `query`/`get` 后 `set`，不要盲目重复添加。

最小 batch：

```json
[
  {"command":"add","parent":"/body","type":"paragraph","props":{"text":"项目复盘报告","style":"Title"}},
  {"command":"add","parent":"/body","type":"paragraph","props":{"text":"一、摘要","style":"Heading1"}},
  {"command":"add","parent":"/body","type":"paragraph","props":{"text":"本项目按期完成核心目标。","style":"Normal"}}
]
```

## 编辑

先执行 `view outline` 和 `view text`，确认真实结构与目标段落；对一个明确 path 做小范围 `set`。顶层 `set` 属性逐项使用 `--prop`，不要把属性裸放进参数。保留未知对象，不通过重建整篇文档来实现局部修改。

## 交付门

- `validate` 零错误。
- `view outline` 有清晰标题层级，`view text` 包含全部关键内容且没有占位符。
- 表格、页眉页脚、页码或用户指定字段可以读回。
- `view html` 和 `view screenshot` 只用于快速发现风险；HTML 预览可能出现最终 PDF 没有的越界，也可能漏报真实裁切，不能单独作为交付结论。需要正式交付时生成 PDF，并以 PDF 逐页渲染为准。
- 用户要求精确页数时使用 `view stats --page-count --json`。
