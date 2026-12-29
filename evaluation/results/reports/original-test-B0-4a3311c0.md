# B0 · original · 测试集 · BM25 · plain

运行 `original-test-B0-4a3311c0`，数据集 `travel-1.0`。开始 2026-12-27T12:58:12.434552Z，结束 2026-12-27T12:58:12.675803Z。共执行 20 条，状态 `completed`。

`python -m evaluation.run --variants B0 --split test --tag original --plain --hardware cpu-xeon-8573c-4v`

配置与逐题结果见同名 JSON。

| 指标 | 数值 | 样本或请求数 |
| --- | ---: | ---: |
| recall_at_1 | 0.9 | 15 |
| recall_at_3 | 0.966667 | 15 |
| recall_at_5 | 1.0 | 15 |
| mrr_at_10 | 1.0 | 15 |
| retrieval_ms_p50 | 1.573 | 20 |
| retrieval_ms_p95 | 7.439 | 20 |
| errors | 0 | 20 |
| timeouts | 0 | 20 |

## 失败与待核查样本

| 编号 | 步骤 | 原因 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| Q22 | retrieval | 前三条未覆盖全部参考依据 | [&#x27;TRAVEL-v2.1-12&#x27;, &#x27;CLAIM-v1.0-08&#x27;] | [&#x27;TRAVEL-v2.1-12&#x27;, &#x27;RAIL-v1.0-04&#x27;, &#x27;FAQ-v1.0-01&#x27;] |
