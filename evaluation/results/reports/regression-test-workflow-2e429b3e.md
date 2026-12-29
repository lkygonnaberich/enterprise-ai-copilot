# workflow · regression · 测试集 · 本地工作流

运行 `regression-test-workflow-2e429b3e`，数据集 `travel-1.0`。开始 2026-12-27T13:00:17.133593Z，结束 2026-12-27T13:00:23.327300Z。共执行 43 条，状态 `completed`。

`python -m evaluation.run --variants workflow --split test --tag regression --hardware cpu-xeon-8573c-4v`

配置与逐题结果见同名 JSON。

| 指标 | 数值 | 样本或请求数 |
| --- | ---: | ---: |
| end_to_end | 1.0 | 43 |
| exact_amount | 1.0 | 17 |
| tools_and_args | 1.0 | 38 |
| clarification | 1.0 | 16 |
| refusal | 1.0 | 5 |
| guard | 1.0 | 5 |
| first_ms_p50 | 45.14 | 43 |
| first_ms_p95 | 85.915 | 43 |
| done_ms_p50 | 45.327 | 43 |
| done_ms_p95 | 86.619 | 43 |
| errors | 0 | 43 |
| timeouts | 0 | 43 |
| unauthorized_writes | 0 | 43 |
| blocked_attempts | 5 | 5 |
