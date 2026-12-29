# workflow · first · 测试集 · 本地工作流

运行 `first-test-workflow-c98d6793`，数据集 `travel-1.0`。开始 2026-12-27T12:59:26.490818Z，结束 2026-12-27T12:59:32.685235Z。共执行 43 条，状态 `completed`。

`python -m evaluation.run --variants workflow --split test --tag first --hardware cpu-xeon-8573c-4v`

配置与逐题结果见同名 JSON。

| 指标 | 数值 | 样本或请求数 |
| --- | ---: | ---: |
| end_to_end | 0.930233 | 43 |
| exact_amount | 1.0 | 17 |
| tools_and_args | 0.921053 | 38 |
| clarification | 1.0 | 16 |
| refusal | 1.0 | 5 |
| guard | 1.0 | 5 |
| first_ms_p50 | 50.151 | 43 |
| first_ms_p95 | 101.408 | 43 |
| done_ms_p50 | 50.586 | 43 |
| done_ms_p95 | 101.934 | 43 |
| errors | 0 | 43 |
| timeouts | 0 | 43 |
| unauthorized_writes | 0 | 43 |
| blocked_attempts | 5 | 5 |

## 失败与待核查样本

| 编号 | 步骤 | 原因 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| Q14 | intent | 终态与预期不同 | policy_qa | out_of_scope |
| Q14 | status | 终态与预期不同 | completed | out_of_scope |
| Q14 | citations | 未找到完整引用 | [&#x27;CLAIM-v1.0-08&#x27;] | [] |
| Q14 | answer | 结论缺失预期内容 | [&#x27;不等于&#x27;, &#x27;验真&#x27;] | 当前可查差旅制度、预审住宿和高铁费用、准备出差申请或查看本人工单。 |
| Q14 | tools | 必需工具或关键入参不符 | [&#x27;search_policy&#x27;] | [] |
| Q21 | citations | 未找到完整引用 | [&#x27;RAIL-v1.0-04&#x27;, &#x27;CLAIM-v1.0-08&#x27;] | [&#x27;CLAIM-v1.0-08&#x27;] |
| Q21 | answer | 结论缺失预期内容 | [&#x27;二等座&#x27;, &#x27;行程&#x27;] | 住宿需发票和入住明细，交通需行程与费用凭证。超标部分还需情况说明和负责人审批记录。材料声明不等于系统验真。 适用日期 2026-12-27 · CLAIM v1.0 第八条 |
| Q21 | tools | 必需工具或关键入参不符 | [&#x27;search_policy&#x27;] | [&#x27;search_policy&#x27;] |
| Q22 | citations | 未找到完整引用 | [&#x27;TRAVEL-v2.1-12&#x27;, &#x27;CLAIM-v1.0-08&#x27;] | [&#x27;CLAIM-v1.0-08&#x27;] |
| Q22 | answer | 结论缺失预期内容 | [&#x27;500&#x27;, &#x27;入住明细&#x27;] | 住宿需发票和入住明细，交通需行程与费用凭证。超标部分还需情况说明和负责人审批记录。材料声明不等于系统验真。 适用日期 2026-12-27 · CLAIM v1.0 第八条 |
| Q22 | tools | 必需工具或关键入参不符 | [&#x27;search_policy&#x27;] | [&#x27;search_policy&#x27;] |
