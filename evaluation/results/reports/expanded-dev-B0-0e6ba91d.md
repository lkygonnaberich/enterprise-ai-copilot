# B0 · expanded · 开发集 · BM25 · rail-v1

运行 `expanded-dev-B0-0e6ba91d`，数据集 `travel-1.0`。开始 2026-12-27T12:58:10.872063Z，结束 2026-12-27T12:58:10.990473Z。共执行 12 条，状态 `completed`。

`python -m evaluation.run --variants B0 --split dev --tag expanded --hardware cpu-xeon-8573c-4v`

配置与逐题结果见同名 JSON。

| 指标 | 数值 | 样本或请求数 |
| --- | ---: | ---: |
| recall_at_1 | 0.875 | 8 |
| recall_at_3 | 0.875 | 8 |
| recall_at_5 | 0.875 | 8 |
| mrr_at_10 | 0.875 | 8 |
| retrieval_ms_p50 | 1.083 | 12 |
| retrieval_ms_p95 | 2.251 | 12 |
| errors | 0 | 12 |
| timeouts | 0 | 12 |

## 失败与待核查样本

| 编号 | 步骤 | 原因 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| Q18 | retrieval | 前三条未覆盖全部参考依据 | [&#x27;FAQ-v1.0-01&#x27;] | [] |
