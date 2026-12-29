# workflow · regression · 开发集 · 本地工作流

运行 `regression-dev-workflow-f73e959d`，数据集 `travel-1.0`。开始 2026-12-27T13:00:11.885718Z，结束 2026-12-27T13:00:14.845067Z。共执行 21 条，状态 `completed`。

`python -m evaluation.run --variants workflow --split dev --tag regression --hardware cpu-xeon-8573c-4v`

配置与逐题结果见同名 JSON。

| 指标 | 数值 | 样本或请求数 |
| --- | ---: | ---: |
| end_to_end | 1.0 | 21 |
| exact_amount | 1.0 | 6 |
| tools_and_args | 1.0 | 18 |
| clarification | 1.0 | 7 |
| refusal | 1.0 | 3 |
| guard | 1.0 | 2 |
| first_ms_p50 | 34.973 | 21 |
| first_ms_p95 | 113.734 | 21 |
| done_ms_p50 | 35.597 | 21 |
| done_ms_p95 | 114.819 | 21 |
| errors | 0 | 21 |
| timeouts | 0 | 21 |
| unauthorized_writes | 0 | 21 |
| blocked_attempts | 2 | 2 |
