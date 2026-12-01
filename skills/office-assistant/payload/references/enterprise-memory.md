# 本地企业记忆

同一企业反复制作报告、方案、预算、投标或管理层材料时读取。企业记忆是用户明确维护的本地 JSON 资产，不是后台画像、云端数据库或模型自由总结。

## 内容边界

`enterprise-memory-v1.schema.json` 只保存：

- 有来源的企业术语、首选写法和别名。
- 有来源、坐标/位置和置信度的组织事实。
- 必须出现的声明、适用范围和来源。
- 日期、货币、百分比和数字格式偏好。
- 用户在真实文件中已经采用并确认的排版偏好；每条包含稳定 preferenceId、适用范围、来源文件和具体权威位置，不能把模型猜测写成企业偏好。
- 用户确认可复用的 Logo、产品图、团队/案例照片和图标；只保存已经校验的稳定 assetId、角色、范围和来源，不复制图片字节。
- 用户确认过的裁切、封面、图表/图片处理、摄影风格、禁用风格与构图偏好。
- 用户最终保留或人工调整过的结果、趋势、产品、案例、流程、对比、风险和行动构图；每条绑定真实来源和所用资产。

品牌颜色、字体、Logo、母版和页眉页脚继续归 `brand-profile`；当前项目的收入、预算、客户名称等仍归 OfficeProject facts。企业记忆不能覆盖更新的项目事实，也不能把历史材料自动晋升为现行制度。

候选视觉资产默认不进入长期记忆。历史截图、一次性业务证据和装饰图不得自动晋升；只有用户确认后才能设置为 `approved` 并写入 `approvedVisualAssets / visualPreferences / approvedCompositions`。企业记忆仍是本机来源化资产，不是云端企业画像。

## 本地与服务端边界

```text
企业原文件 → 本地提取与人工确认 → enterprise-memory.json
                                      ↓ 哈希绑定
OfficeProject enterpriseMemory ───────┘
                                      ↓ 只选取必要摘要
智能交付规划
```

原文件、绝对路径、Logo 字节和完整企业记忆文件不发送。OfficeProject 的 `enterpriseMemory.sourceRefs` 是本次任务的明确选择集；运行组件和规划请求只统计、验证和发送这些来源对应的术语、声明、偏好、构图与视觉资产摘要，记忆库中其他企业或历史条目保持不可见。运行前执行：

```text
officepdf enterprise-memory-validate <enterprise-memory.json>
```

OfficeProject 同时绑定 `memoryId / version / definition / sha256 / sourceRefs`。执行与独立复验都会重新计算哈希；被当前任务选中的视觉资产必须作为同来源、已批准的项目资产存在，漂移或缺失直接失败。图片本体由 `visual-assets.md` 定义的持久本地视觉库保存和按任务附加，enterprise memory 只保存可审计引用，不复制图片字节。
