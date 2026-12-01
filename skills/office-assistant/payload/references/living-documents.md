# 可持续更新的活文档

周期月报、季度复盘、投标迭代、预算滚动更新或需要长期维护的交付包读取。一次性交付不必启用。

## 稳定身份与影响图

设置 `goal.livingDocumentVersion=1`，保持以下 ID 跨版本稳定：

- `projectId / lineageId`
- `sourceId / factId`
- `deliverableId`
- `representationChoiceId / evidenceId`
- `diagramId`

`livingDocument.dependencies` 只描述输入到产物的依赖：source、fact、brand、communication、enterprise_memory → deliverable 或 diagram。服务端从已经验收的计划确定性生成这张图；模型不另造第二套更新计划。

比较相邻版本：

```text
officepdf project-impact <上一版-office-project.json> <当前版-office-project.json>
```

回执列出 changedInputs、affectedDeliverables、affectedDiagrams、unaffectedDeliverables 和逐项原因。PDF 会跟随其可编辑源文件进入影响闭包；变化的 DiagramSpec 会影响实际放置它的 Word/PPT。

## 更新方式

1. 更新来源哈希和事实值，不改稳定 ID。
2. 运行 `project-impact`，只选择受影响文件和图形。
3. 运行增量执行；运行组件复制未受影响文件的原有字节，只重新生成影响闭包中的文件和 DiagramSpec：

   ```text
   officepdf project-execute <当前版.json> --previous-project <上一版.json> --existing-dir <上一版交付目录> --out-dir <新版交付目录> --officecli <绝对路径>
   ```

   受影响文件以“上一版已验收且包含用户人工修改的产物”为实际基线，再应用当前已验哈希的 editScript；未受影响文件逐字节复用。这样不会因为数据更新而把用户上个月手工调整的措辞、单元格或版式恢复成原始模板。
4. 仍用同一个 `project-check` 对新版完整目录执行整包独立验收。
5. 只有新版全部通过，才把 revision 作为新的可持续基线。

发布验收必须同时覆盖两种更新：一是经营指标变化导致 Word、Excel、PPT 与派生 PDF 全部进入影响闭包；二是只修改报告附录风险等局部事实时，仅重做报告及其 PDF，其他四份产物逐字节复用。只验证“所有文件都重做”不能证明稳定 ID 和局部更新已经闭环。

强制覆盖现有交付目录前先运行 `project-plan`；成功后保留 `.rollback`，用 `project-rollback` 一键撤销。回滚采用目录原子切换，旧版和新版互为撤销/重做状态。

影响分析不是交付豁免：最终项目仍要执行完整事实一致性、可编辑性、PDF 逐页和图形回读。无法证明某项不受影响时，把它纳入更新，不猜测复用。
