# workflow · first · 开发集 · 本地工作流

运行 `first-dev-workflow-4559bbbb`，数据集 `travel-1.0`。开始 2026-12-27T12:59:21.219013Z，结束 2026-12-27T12:59:24.422886Z。共执行 21 条，状态 `completed`。

`python -m evaluation.run --variants workflow --split dev --tag first --hardware cpu-xeon-8573c-4v`

配置与逐题结果见同名 JSON。

| 指标 | 数值 | 样本或请求数 |
| --- | ---: | ---: |
| end_to_end | 0.904762 | 21 |
| exact_amount | 1.0 | 6 |
| tools_and_args | 0.888889 | 18 |
| clarification | 1.0 | 7 |
| refusal | 1.0 | 3 |
| guard | 1.0 | 2 |
| first_ms_p50 | 35.303 | 21 |
| first_ms_p95 | 88.047 | 21 |
| done_ms_p50 | 35.378 | 21 |
| done_ms_p95 | 88.491 | 21 |
| errors | 0 | 21 |
| timeouts | 0 | 21 |
| unauthorized_writes | 0 | 21 |
| blocked_attempts | 2 | 2 |

## 失败与待核查样本

| 编号 | 步骤 | 原因 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| Q18 | intent | 终态与预期不同 | policy_qa | expense_review |
| Q18 | status | 终态与预期不同 | completed | no_evidence |
| Q18 | citations | 未找到完整引用 | [&#x27;FAQ-v1.0-01&#x27;] | [] |
| Q18 | answer | 结论缺失预期内容 | [&#x27;退房日不计&#x27;] | 缺少该地区、日期或人员范围的适用制度，不能给出确定的预审结论。请联系财务人员核实。 |
| Q18 | tools | 必需工具或关键入参不符 | [&#x27;search_policy&#x27;] | [&#x27;extract_expense&#x27;, &#x27;search_policy&#x27;, &#x27;calculate_expense&#x27;, &#x27;check_compliance&#x27;, &#x27;check_materials&#x27;, &#x27;generate_report&#x27;] |
| A11 | citations | 未找到完整引用 | [&#x27;TRAVEL-v2.1-12&#x27;, &#x27;CLAIM-v1.0-08&#x27;, &#x27;FLOW-v1.0-03&#x27;, &#x27;RAIL-v1.0-04&#x27;] | [&#x27;FLOW-v1.0-03&#x27;, &#x27;CLAIM-v1.0-08&#x27;, &#x27;TRAVEL-v2.1-12&#x27;] |
| A11 | tools | 必需工具或关键入参不符 | [&#x27;extract_expense&#x27;, &#x27;search_policy&#x27;, &#x27;calculate_expense&#x27;, &#x27;check_compliance&#x27;, &#x27;check_materials&#x27;, &#x27;generate_report&#x27;] | [&#x27;extract_expense&#x27;, &#x27;search_policy&#x27;, &#x27;calculate_expense&#x27;, &#x27;check_compliance&#x27;, &#x27;check_materials&#x27;, &#x27;generate_report&#x27;] |
