# Word 可填写表单专项

适用于入职登记、申请、问卷、检查表等需要内容控件的 DOCX。

## 构建顺序

1. 创建文档并添加标题、说明、标签和 SDT 控件；先用 `help docx add sdt` 确认当前属性。
2. 文本、下拉和日期控件都要有唯一、可理解的 `alias` 与 `tag`；下拉选项和日期格式随控件创建写入。
3. `view forms` 读回控件路径、类型、alias、tag 和选项。
4. 如需保护，先让内容可填写但控件不可误删，再最后设置 forms protection；每次底层写入后立刻读回 XML 和表单状态。

示例骨架：

```json
[
  {"command":"add","parent":"/body","type":"sdt","props":{"type":"text","alias":"姓名","tag":"employee_name","text":"请输入姓名"}},
  {"command":"add","parent":"/body","type":"sdt","props":{"type":"dropdown","alias":"部门","tag":"department","items":"技术部,产品部,市场部,其他"}},
  {"command":"add","parent":"/body","type":"sdt","props":{"type":"date","alias":"入职日期","tag":"start_date","format":"yyyy-MM-dd"}}
]
```

底层 `raw-set` 不放入 batch，也不自动重放。affected count 或读回不一致就视为未证明成功。交付前确认控件可填写、非填写区域保护符合用户要求、`view forms` 与原始 XML 一致、`validate` 通过。

DOCX 内容控件和 PDF AcroForm 是两种不同的交互模型。普通 Word→PDF 导出会把内容控件压平，不能把“页面上看得到输入框”当成 PDF 可填写。用户明确需要可填写 PDF 时，OfficeProject 的 PDF 交付物必须声明 `requiredChecks:["fillable_pdf_fields"]`，并采用已有 AcroForm 模板或明确的 PDF 表单制作流程；验收必须回读到真实 PDF 字段。只保留了 Word 内容控件而 PDF 字段数为零时，交付判定为失败，不能报告成功。
