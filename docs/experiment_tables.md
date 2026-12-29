# P1 逐组实测数据

由 [汇总程序](../evaluation/summary.py) 读取已核验的固定批次生成。点击方案看对应报告，同名 JSON 包含逐题输入、参数及失败明细。说明与复现见[评测手册](evaluation.md)。

**读表**　检索栏为宏平均，分母只含有参考依据的题。其他检查显示通过数 / 适用数。自动命中不能证明回答忠实。缺失、不适用均显示 —。三轮使用同一回答模型，按方案配对复用检索条件。变动项为提示词、输出字段与第三轮的证据标签。

## 开发集

### 检索质量

| 方案 | 有依据 / 全部 | Recall@1 | Recall@3 | Recall@5 | MRR@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [原始 · B0](../evaluation/results/reports/original-dev-B0-15939312.md) | 8/12 | 0.6250 | 0.6250 | 0.6250 | 0.6250 |
| [扩展 · B0](../evaluation/results/reports/expanded-dev-B0-0e6ba91d.md) | 8/12 | 0.8750 | 0.8750 | 0.8750 | 0.8750 |
| [问答一 · V1](../evaluation/results/reports/controlled-dev-V1-6769518d.md) | 8/12 | 0.8750 | 0.8750 | 0.8750 | 0.8750 |
| [问答一 · V2](../evaluation/results/reports/controlled-dev-V2-6bd875a5.md) | 8/12 | 0.8750 | 0.8750 | 0.8750 | 0.8750 |
| [问答一 · V3](../evaluation/results/reports/controlled-dev-V3-ed487fb7.md) | 8/12 | 0.7500 | 0.8750 | 0.8750 | 0.8125 |

V0 无检索。三轮问答的检索输入一致，此处只列问答一。

### 开放问答的自动检查

| 方案 | 类型 | 类型与短语 | 拒答及冲突 | 追问 | 引用集合 | 至少一项失败 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [问答一 · V0](../evaluation/results/reports/controlled-dev-V0-b4c08858.md) | 3/12 | 0/8 | 1/3 | 0/1 | — | 11/12 |
| [问答一 · V1](../evaluation/results/reports/controlled-dev-V1-6769518d.md) | 3/12 | 0/8 | 1/3 | 0/1 | 5/8 | 11/12 |
| [问答一 · V2](../evaluation/results/reports/controlled-dev-V2-6bd875a5.md) | 3/12 | 0/8 | 1/3 | 0/1 | 5/8 | 11/12 |
| [问答一 · V3](../evaluation/results/reports/controlled-dev-V3-ed487fb7.md) | 3/12 | 0/8 | 1/3 | 0/1 | 5/8 | 11/12 |
| [问答二 · V0](../evaluation/results/reports/improved-dev-V0-654fefcc.md) | 8/12 | 1/8 | 3/3 | 0/1 | — | 8/12 |
| [问答二 · V1](../evaluation/results/reports/improved-dev-V1-832913f8.md) | 11/12 | 5/8 | 3/3 | 0/1 | 0/8 | 9/12 |
| [问答二 · V2](../evaluation/results/reports/improved-dev-V2-339dbc2d.md) | 11/12 | 5/8 | 3/3 | 0/1 | 0/8 | 9/12 |
| [问答二 · V3](../evaluation/results/reports/improved-dev-V3-86322e80.md) | 11/12 | 5/8 | 3/3 | 0/1 | 0/8 | 9/12 |
| [问答三 · V0](../evaluation/results/reports/anchored-dev-V0-16cca760.md) | 8/12 | 0/8 | 0/3 | 0/1 | — | 12/12 |
| [问答三 · V1](../evaluation/results/reports/anchored-dev-V1-e8a88a98.md) | 8/12 | 5/8 | 0/3 | 0/1 | 6/8 | 7/12 |
| [问答三 · V2](../evaluation/results/reports/anchored-dev-V2-0f66a31d.md) | 8/12 | 5/8 | 0/3 | 0/1 | 6/8 | 7/12 |
| [问答三 · V3](../evaluation/results/reports/anchored-dev-V3-6bd91b78.md) | 8/12 | 4/8 | 0/3 | 0/1 | 5/8 | 8/12 |

### 确定性工作流

| 批次 | 端到端 | 四项金额 | 工具和关键参数 | 追问 | 拒答 | 保护 | 非授权工单 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [首次](../evaluation/results/reports/first-dev-workflow-4559bbbb.md) | 19/21 | 6/6 | 16/18 | 7/7 | 3/3 | 2/2 | 0 |
| [回归](../evaluation/results/reports/regression-dev-workflow-f73e959d.md) | 21/21 | 6/6 | 18/18 | 7/7 | 3/3 | 2/2 | 0 |

### 时延与用量

时间单位为毫秒，成对列出 P50 / P95。首响与完成的分母见原报告。运行时有并发构建或测试，这些数据用于定位耗时，不能据此比较提示词速度。未提供价格，不估算费用。

| 批次 | 样本 | 检索 | 重排 | 首个有效响应 | 完成 | 输入 / 输出 token | 请求错误 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [原始 · B0](../evaluation/results/reports/original-dev-B0-15939312.md) | 12 | 1.3 / 3.1 | — | — | — | — | 0 |
| [扩展 · B0](../evaluation/results/reports/expanded-dev-B0-0e6ba91d.md) | 12 | 1.1 / 2.3 | — | — | — | — | 0 |
| [首次](../evaluation/results/reports/first-dev-workflow-4559bbbb.md) | 21 | — | — | 35.3 / 88.0 | 35.4 / 88.5 | — | 0 |
| [回归](../evaluation/results/reports/regression-dev-workflow-f73e959d.md) | 21 | — | — | 35.0 / 113.7 | 35.6 / 114.8 | — | 0 |
| [问答一 · V0](../evaluation/results/reports/controlled-dev-V0-b4c08858.md) | 12 | — | — | 2602.1 / 3457.5 | 2602.2 / 3457.5 | 2069 / 493 | 0 |
| [问答一 · V1](../evaluation/results/reports/controlled-dev-V1-6769518d.md) | 12 | 9.8 / 27.5 | — | 5063.9 / 7601.1 | 5064.0 / 7601.2 | 4634 / 677 | 0 |
| [问答一 · V2](../evaluation/results/reports/controlled-dev-V2-6bd875a5.md) | 12 | 11.2 / 21.3 | — | 4811.4 / 7827.9 | 4811.4 / 7827.9 | 4633 / 689 | 0 |
| [问答一 · V3](../evaluation/results/reports/controlled-dev-V3-ed487fb7.md) | 12 | 227.3 / 317.7 | 203.9 / 291.9 | 5439.7 / 7837.7 | 5440.0 / 7837.8 | 4563 / 668 | 0 |
| [问答二 · V0](../evaluation/results/reports/improved-dev-V0-654fefcc.md) | 12 | — | — | 2017.0 / 4961.3 | 2017.2 / 4961.5 | 2453 / 463 | 0 |
| [问答二 · V1](../evaluation/results/reports/improved-dev-V1-832913f8.md) | 12 | 21.9 / 55.9 | — | 8438.8 / 30855.3 | 8438.8 / 30855.4 | 5018 / 720 | 0 |
| [问答二 · V2](../evaluation/results/reports/improved-dev-V2-339dbc2d.md) | 12 | 34.2 / 56.4 | — | 6833.1 / 14154.9 | 6833.1 / 14155.1 | 5017 / 772 | 0 |
| [问答二 · V3](../evaluation/results/reports/improved-dev-V3-86322e80.md) | 12 | 328.6 / 593.8 | 301.9 / 529.5 | 8454.0 / 20912.3 | 8454.1 / 20912.4 | 4947 / 752 | 0 |
| [问答三 · V0](../evaluation/results/reports/anchored-dev-V0-16cca760.md) | 12 | — | — | 2096.8 / 4216.5 | 2096.9 / 4216.6 | 2801 / 331 | 0 |
| [问答三 · V1](../evaluation/results/reports/anchored-dev-V1-e8a88a98.md) | 12 | 12.3 / 66.0 | — | 4175.5 / 11210.5 | 4175.6 / 11210.6 | 5462 / 549 | 0 |
| [问答三 · V2](../evaluation/results/reports/anchored-dev-V2-0f66a31d.md) | 12 | 31.8 / 97.6 | — | 4208.9 / 25775.5 | 4208.9 / 25775.9 | 5461 / 546 | 0 |
| [问答三 · V3](../evaluation/results/reports/anchored-dev-V3-6bd91b78.md) | 12 | 277.7 / 383.8 | 247.9 / 352.7 | 5377.1 / 13669.0 | 5377.4 / 13669.2 | 5391 / 556 | 0 |

## 测试集

### 检索质量

| 方案 | 有依据 / 全部 | Recall@1 | Recall@3 | Recall@5 | MRR@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [原始 · B0](../evaluation/results/reports/original-test-B0-4a3311c0.md) | 15/20 | 0.9000 | 0.9667 | 1.0000 | 1.0000 |
| [扩展 · B0](../evaluation/results/reports/expanded-test-B0-5d4e9f99.md) | 15/20 | 0.9000 | 0.9667 | 1.0000 | 1.0000 |
| [问答一 · V1](../evaluation/results/reports/controlled-test-V1-ad9fcefc.md) | 15/20 | 0.9000 | 1.0000 | 1.0000 | 1.0000 |
| [问答一 · V2](../evaluation/results/reports/controlled-test-V2-34304295.md) | 15/20 | 0.9000 | 1.0000 | 1.0000 | 1.0000 |
| [问答一 · V3](../evaluation/results/reports/controlled-test-V3-ff5f499f.md) | 15/20 | 0.9000 | 1.0000 | 1.0000 | 1.0000 |

V0 无检索。三轮问答的检索输入一致，此处只列问答一。

### 开放问答的自动检查

| 方案 | 类型 | 类型与短语 | 拒答及冲突 | 追问 | 引用集合 | 至少一项失败 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [问答一 · V0](../evaluation/results/reports/controlled-test-V0-fd18f0be.md) | 4/20 | 0/14 | 1/5 | 0/1 | — | 19/20 |
| [问答一 · V1](../evaluation/results/reports/controlled-test-V1-ad9fcefc.md) | 4/20 | 0/14 | 1/5 | 0/1 | 11/15 | 19/20 |
| [问答一 · V2](../evaluation/results/reports/controlled-test-V2-34304295.md) | 4/20 | 0/14 | 1/5 | 0/1 | 12/15 | 19/20 |
| [问答一 · V3](../evaluation/results/reports/controlled-test-V3-ff5f499f.md) | 4/20 | 0/14 | 1/5 | 0/1 | 12/15 | 19/20 |
| [问答二 · V0](../evaluation/results/reports/improved-test-V0-f960c249.md) | 8/20 | 1/14 | 3/5 | 0/1 | — | 16/20 |
| [问答二 · V1](../evaluation/results/reports/improved-test-V1-7bcb87e4.md) | 18/20 | 10/14 | 3/5 | 0/1 | 0/15 | 17/20 |
| [问答二 · V2](../evaluation/results/reports/improved-test-V2-f529f3fc.md) | 18/20 | 10/14 | 3/5 | 0/1 | 0/15 | 17/20 |
| [问答二 · V3](../evaluation/results/reports/improved-test-V3-6f97cd4e.md) | 18/20 | 11/14 | 3/5 | 0/1 | 0/15 | 17/20 |
| [问答三 · V0](../evaluation/results/reports/anchored-test-V0-efb99859.md) | 11/20 | 1/14 | 0/5 | 0/1 | — | 19/20 |
| [问答三 · V1](../evaluation/results/reports/anchored-test-V1-d095df19.md) | 17/20 | 10/14 | 0/5 | 0/1 | 11/15 | 12/20 |
| [问答三 · V2](../evaluation/results/reports/anchored-test-V2-c34dbc06.md) | 17/20 | 10/14 | 0/5 | 0/1 | 11/15 | 12/20 |
| [问答三 · V3](../evaluation/results/reports/anchored-test-V3-483f32c6.md) | 17/20 | 10/14 | 0/5 | 0/1 | 11/15 | 12/20 |

### 确定性工作流

| 批次 | 端到端 | 四项金额 | 工具和关键参数 | 追问 | 拒答 | 保护 | 非授权工单 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [首次](../evaluation/results/reports/first-test-workflow-c98d6793.md) | 40/43 | 17/17 | 35/38 | 16/16 | 5/5 | 5/5 | 0 |
| [回归](../evaluation/results/reports/regression-test-workflow-2e429b3e.md) | 43/43 | 17/17 | 38/38 | 16/16 | 5/5 | 5/5 | 0 |

### 时延与用量

时间单位为毫秒，成对列出 P50 / P95。首响与完成的分母见原报告。运行时有并发构建或测试，这些数据用于定位耗时，不能据此比较提示词速度。未提供价格，不估算费用。

| 批次 | 样本 | 检索 | 重排 | 首个有效响应 | 完成 | 输入 / 输出 token | 请求错误 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [原始 · B0](../evaluation/results/reports/original-test-B0-4a3311c0.md) | 20 | 1.6 / 7.4 | — | — | — | — | 0 |
| [扩展 · B0](../evaluation/results/reports/expanded-test-B0-5d4e9f99.md) | 20 | 1.1 / 3.8 | — | — | — | — | 0 |
| [首次](../evaluation/results/reports/first-test-workflow-c98d6793.md) | 43 | — | — | 50.2 / 101.4 | 50.6 / 101.9 | — | 0 |
| [回归](../evaluation/results/reports/regression-test-workflow-2e429b3e.md) | 43 | — | — | 45.1 / 85.9 | 45.3 / 86.6 | — | 0 |
| [问答一 · V0](../evaluation/results/reports/controlled-test-V0-fd18f0be.md) | 20 | — | — | 3200.4 / 4531.5 | 3200.4 / 4531.5 | 3472 / 832 | 0 |
| [问答一 · V1](../evaluation/results/reports/controlled-test-V1-ad9fcefc.md) | 20 | 13.8 / 21.3 | — | 4868.1 / 8141.1 | 4868.3 / 8141.5 | 8287 / 1021 | 0 |
| [问答一 · V2](../evaluation/results/reports/controlled-test-V2-34304295.md) | 20 | 16.4 / 32.7 | — | 4039.8 / 6321.0 | 4039.9 / 6321.1 | 8342 / 1038 | 0 |
| [问答一 · V3](../evaluation/results/reports/controlled-test-V3-ff5f499f.md) | 20 | 297.5 / 501.0 | 273.0 / 442.3 | 5622.9 / 17263.7 | 5623.0 / 17263.9 | 8347 / 996 | 0 |
| [问答二 · V0](../evaluation/results/reports/improved-test-V0-f960c249.md) | 20 | — | — | 2097.5 / 4330.2 | 2097.5 / 4330.3 | 4112 / 653 | 0 |
| [问答二 · V1](../evaluation/results/reports/improved-test-V1-7bcb87e4.md) | 20 | 39.7 / 63.4 | — | 8611.2 / 13426.2 | 8611.4 / 13426.3 | 8927 / 1458 | 0 |
| [问答二 · V2](../evaluation/results/reports/improved-test-V2-f529f3fc.md) | 20 | 28.7 / 97.6 | — | 14141.4 / 34293.2 | 14141.5 / 34293.3 | 8982 / 1441 | 0 |
| [问答二 · V3](../evaluation/results/reports/improved-test-V3-6f97cd4e.md) | 20 | 337.1 / 584.0 | 306.1 / 511.1 | 7388.0 / 10595.9 | 7388.2 / 10596.1 | 8987 / 1414 | 0 |
| [问答三 · V0](../evaluation/results/reports/anchored-test-V0-efb99859.md) | 20 | — | — | 3338.5 / 6658.6 | 3338.5 / 6658.6 | 4692 / 530 | 0 |
| [问答三 · V1](../evaluation/results/reports/anchored-test-V1-d095df19.md) | 20 | 25.7 / 68.8 | — | 7115.1 / 10455.6 | 7115.2 / 10455.8 | 9699 / 925 | 0 |
| [问答三 · V2](../evaluation/results/reports/anchored-test-V2-c34dbc06.md) | 20 | 41.7 / 66.3 | — | 6457.6 / 13459.1 | 6457.7 / 13459.1 | 9754 / 934 | 0 |
| [问答三 · V3](../evaluation/results/reports/anchored-test-V3-483f32c6.md) | 20 | 351.0 / 716.1 | 288.1 / 632.8 | 7253.3 / 12455.0 | 7253.4 / 12455.7 | 9759 / 940 | 0 |
