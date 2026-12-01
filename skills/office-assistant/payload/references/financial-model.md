# Excel 财务模型专项

默认以可审计、可修改为第一目标，不追求无必要的大而全。一个三年模型通常使用：`Assumptions`、`Revenue`、`P&L`、`Cash Flow`、`Valuation`、`Summary`。

## 公式纪律

- 假设只在输入区维护；计算表引用假设，不重复硬编码。
- 写入顺序：Assumptions → Revenue → P&L → Cash Flow → Valuation → Summary。
- 每张表分小批写入，随后读取关键公式与缓存值，再进入下游。
- 明确单位、币种、期间和正负号；收入、成本、利润、现金流与估值时间轴一致。
- 用户未提供的数据必须标注为示例假设，不能冒充真实财务数据。

## 最小验收

读回增长率、毛利、EBITDA、自由现金流、企业价值和股权价值；检查现金桥接或平衡检查为 `OK`；公式错误为零；Summary 的 KPI 和图表与底层数值一致；`validate` 与 `view issues` 通过。`view html` 仅作快速预览；正式交付还要核对实际列宽，PDF 任务必须运行源文件语义对比并逐页检查。
