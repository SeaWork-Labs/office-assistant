# Excel（XLSX）工作流

## 适用任务

数据表、计算表、预算、计划、清单、图表、数据分析，以及既有工作簿的读取、公式修正和格式更新。财务模型或数据看板还要读取对应专项参考。

## 事实优先

1. 新建后先 `view outline`，读取真实默认工作表名；不要假定一定叫 `Sheet1`。
2. 新增目标表后再次 outline。只有证明至少一个目标表存在，才能删除默认表。
3. 编辑既有工作簿时先读工作表、已用区域、关键单元格、公式和命名范围，保留未知对象。
4. 公式按依赖顺序写入并逐段读回缓存值。比率使用 `IFERROR` 或显式分母判断。
5. 完成内容后对实际使用列执行 `autofit=true`，再读回列宽；必须使用列路径，例如 `officecli set <book.xlsx> /Sheet1/col[A] --prop autofit=true`，不要把 `autofit` 写到单元格区域。表头、长文本、百分比和货币列不得只依赖默认宽度。

最小 batch：

```json
[
  {"command":"set","path":"/数据/A1","props":{"value":"月份","bold":"true"}},
  {"command":"set","path":"/数据/B1","props":{"value":"销售额","bold":"true"}},
  {"command":"set","path":"/数据/C3","props":{"formula":"IFERROR(B3/B2-1,0)","numberformat":"0.0%"}}
]
```

图表、条件格式、数据验证或命名范围先运行对应 `help xlsx add ...`；只引用真实 cell range，不猜 `chartType` 或属性名。一次 `get` 只读一个 DOM path。

## 交付门

- outline 证明表名、顺序和可见性正确。
- 关键输入、公式和缓存结果可读回，无 `#REF!`、`#DIV/0!`、`#VALUE!`、`#NAME?` 或意外 `#N/A`。
- 数字、货币、百分比和日期格式正确。
- `validate` 与 `view issues` 没有结构错误；但它们当前不能证明列宽、文字裁切或 PDF 数值语义正确。
- `view html` 只用于快速预览。指定范围截图若只得到局部小图，应改看完整工作表或最终 PDF，不把范围截图当作交付证据。
- 需要 PDF 时用源 XLSX 参与 `officepdf check --source`，核对百分比等显示文本，再查看最终 PDF 的逐页渲染图。
