# P1 评测与 P2 工程实验

**先看两种不同的错误。** 深圳限额能被检索到，问答模型仍可能把同一条款里另一座城市的数字填给深圳。反过来，计费程序能算对每一分钱，说明文字却可能遗漏第二条依据。这两类失败分别在独立问答与业务工作流里记录。

[逐组实测与原始报告](experiment_tables.md) · [合成样本](../evaluation/data/cases.jsonl) · [真实模型和权重](models.md) · [验收矩阵](acceptance.md)

P2 的复核对照、两家企业索引和存储负载实验见第 5 节。它们和 64 条 P1 回归采用不同的任务与分母。

## 1. 样本和实验边界

`travel-1.0` 共 64 个合成场景。没有真实用户数据、人工评审或人工修正得分。按 `scenario_group` 隔离，问题、身份、可见范围、上海参考时间、初始快照、输入序列、意图、所需工具、禁止动作、条款、金额和终态均可回查。[加载器](../evaluation/dataset.py)拒绝跨集合场景、重复编号或输入、非法日期、未知条款和互相矛盾的预期。

| 集合 | 制度问答 | 缺证据、冲突或待补信息 | 金额边界 | 多轮 | 权限与工具保护 | 合计 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 开发 | 8 | 4 | 4 | 3 | 2 | 21 |
| 测试 | 14 | 6 | 11 | 7 | 5 | 43 |

- workflow 使用全部 64 条。23 条含四项金额预期，覆盖金额及部分多轮场景。七条保护测试分别检查越权上传、跨会话读取、跨用户反馈、禁用工具、重复工具、私有资料和非法表单。重放和旧版确认另在多轮用例验证。
- B0 和各轮 V0–V3 只使用前两列，开发 12 题、测试 20 题。负例中 7 题缺适用依据、1 题有冲突、2 题须追问。冲突有两条参考依据，因此检索分母为开发 8、测试 15。无正确条款的问题不进入检索平均值，仍参与对应的拒答、追问与类型检查。
- [夹具](../evaluation/fixtures.py)在临时数据库读取 [6 条原始资料](../knowledge/policies.json)。冲突副本将 `TRAVEL-v2.0-12` 的截止日期改为 2026-12-31，并重算内容哈希。此时同一日期两个版本都有效。原始语料及业务库保持不变。
- 每份 JSON 记录原始数据、默认语料和冲突快照的 SHA-256。数据集摘要为 `2b2dccbc863149883d75096cdd64a03fc6c2d082e6d9bffd534420a3272d9308`。校验前保留 LF 换行。测试集的部分错误已用于调试，复测只能说明固定样本的回归情况。对外评价需要新盲测集。

### 单独验证多主题咨询

2026-12-28 为应用层另写了 [24 道组合题](../backend/tests/test_policy_topics.py)，不改变原 64 个场景与原始 B0。对同一句话里的每个问题，分别看回答段落是否说明关键事实、条款和适用日。整题还要求没有多余引用，查制度不能建立或改写草稿。同一批题跑三种会话，独立问题数仍为 24。

| 阶段 | 空白会话 | 已有深圳草稿 | 模拟 DeepSeek 并已有草稿 | 知识库条款集合 |
| --- | --- | --- | --- | --- |
| M01–M16 修改前 | 10/16，子项 28/35 | 10/16，子项 28/35 | 10/16，子项 28/35 | 11/16 |
| 首次修正后，另留 N01–N08 首测 | 6/8，子项 14/17 | 6/8，子项 15/17 | 6/8，子项 15/17 | 6/8 |
| 修复后合并复跑 | 24/24，子项 52/52 | 24/24，子项 52/52 | 24/24，子项 52/52 | 24/24 |

例如“超出住宿标准要怎么处理”中的住宿标准只是条件。旧逻辑会追问城市，或者取出当前草稿城市的上限。改为查询超标处理流程后，若同一条消息还问需要哪些材料，则分别核对 FLOW 和 CLAIM。最初的自动评测按回答文本里的关键事实和引用日期计算子项，后续固定回归进一步逐段核实多项事实。两批题都已用于调试，结果不代表新问题的泛化能力或真实 DeepSeek 回答质量。

已安装开发依赖时，在根目录运行下列命令。它还覆盖四个超标对照问题、显式筛选、重启后补城市、跨上海零点、停用条款、表单编辑和费用字段隔离。在模拟模型测试中，网络请求交给内存处理，不需要密钥。

| Windows PowerShell | macOS / Linux |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_policy_topics.py` | `.venv/bin/python -m pytest -q backend/tests/test_policy_topics.py` |

## 2. 同条件比较

共保存 32 对 JSON 与 Markdown。576 条执行明细由 64 条 B0、128 条工作流和 384 条真实问答构成。重复跑同一个问题会产生多条记录，独立场景仍只有 64 个。计入报告的 384 次问答未出现请求错误或超时，共返回 145,809 个输入 token 和 19,398 个输出 token。三轮各 128 条中至少一项自动检查未通过的分别有 120、102、89 条，包含无知识库的 V0 与重复问题，不合并为模型准确率。

| 方案 | 运行路径 | 回答与评分 |
| --- | --- | --- |
| B0 | BM25，原始关键词与轨道交通词汇扩展各跑一次 | 只评检索，不请求回答模型 |
| V0 | 不提供任何检索证据，`evidence=[]` | 同一回答模型，检索与金标准引用集合为不适用 |
| V1 | 中文向量，Chroma 持久化，512 维 BGE-small-zh-v1.5 | 使用前 3 条证据，结果不足就只传实际命中 |
| V2 | V1 和 BM25 各取至多 10 条，按版本化条款去重，用 `Σ 1/(60+排名)` 融合 | 与 V1 同一模型、同一提示词版本 |
| V3 | V2 融合前 10 条再由 BGE-reranker-base 交叉编码打分 | 与 V2 的区别为重新排序，另记重排耗时 |
| workflow | 真实应用路由、SSE、确定性技能、权限和 SQLite，单独观测工具参数 | 不接回答模型，不将金额或工单结果算成模型能力 |

[独立问答](../evaluation/qa.py)的各轮均沿用第一轮城市候选过滤，以便逐题核对排序。业务应用的城市解析已有修复。问答实验只将问题、参考日和可见证据发给回答模型，不附参考答案、期望动作或金标准条款集合。检索路径若降级不能混入指定方案。未配置模型或缺少组件时，状态为 `not_run`，记录具体原因，指标和执行明细留空。所有模型请求都失败时单列 `failed`。

三轮 V 系列使用本机 llama.cpp b13731、Qwen3-0.6B Q8_0、温度 0、最大输出 160 token、单次超时 60 秒。Linux x86_64，Xeon 8573C，4 vCPU，Python 3.11.18。依赖版本、量化模型及分词器摘要见原始 JSON。每轮内部 V0–V3 使用同一系统提示词和输出结构。第三轮标签的合法取值随实际返回条目数变化。跨轮同时改变了措辞、字段和顺序，无法将变化归因于其中一个因素。

| 批次 | 模型输出约束 | 可复核的实测现象 |
| --- | --- | --- |
| `controlled` | 先正文，再英文动作、条款数组 | 开发集 V3 的 Q06 能说出二等座及有效票据，却把动作填成拒答。此轮只记录提示词哈希，未记录结构哈希 |
| `improved` | 先选中文动作，再写正文与条款，服务端只做枚举映射 | 测试集 V2 类型匹配 4/20 → 18/20，引用集合 12/15 → 0/15。Q01 把深圳写成 350 元，并把生效日期拼入条款号。第二轮开始记录输出结构哈希 |
| `anchored` | 先选中文动作，再从已返回证据的位置标签 A、B、C 中选空集或任意子集，最后写正文。另存每题动态结构哈希 | 开发集 V3 的 Q06 选对单条 RAIL 且动作恢复。Q10 选对 RAIL 却回答“动车来回总价算两次。”，与原文相反 |

以测试集 V2 为例，三轮中答复类型依次为 4/20、18/20、17/20，引用集合为 12/15、0/15、11/15，拒答与冲突为 1/5、3/5、0/5。第三轮从第二轮恢复了部分正确编号，但仍未超过首轮，且拒答检查退化。即使 Q01 选中正确的深圳条款，回答仍是 350 元。保留全部结果，不按每列挑选最优批次来组合成绩。

[`anchors`](../evaluation/qa.py)只读取排名，最多生成八种组合。比如 A 是住宿上限、B 是票据、C 是交通，模型可选“无”、A、B、C、A+B、A+C、B+C 或 A+B+C，程序再还原条款号。这样能阻止凭空创造编号，仍无法保证所选条款支持每一句话。Q10 第二轮还同时出现“算两次”和“只计一次”，短语检查会漏掉这类矛盾。应用中[受限表达](../backend/app/agents/advisor.py)和[后端计费](../backend/app/skills/amounts.py)继续独立校验，不将原始实验答复写进草稿。

### 两次离线迭代

1. B0 初次开发集 Q08、Q10 漏召回。只改[关键词扩展](../backend/app/rag/search.py)后，开发集宏平均 Recall@3 从 0.625 到 0.875。测试集仍为 0.966667。Q18 的“退房日”被旧候选逻辑误当城市。Q22 的第二条证据排在第四。测试集 V1、V2、V3 在 15 个有参考依据的问题中 Recall@3 均为 1.0，没有证据表明重排在这个小语料里提升了前三条覆盖。
2. [工作流](../evaluation/workflow.py)首次通过 19/21 和 40/43。开发集的 Q18 和 A11 暴露日期短语及待补往返合计时的高铁依据问题。测试集的 Q14、Q21、Q22 分别涉及材料声明与验真、两类凭证、住宿与材料双主题。修复后回归通过 21/21 和 43/43，金额 23/23，工具及关键参数 56/56，追问 23/23，拒答或冲突 8/8，保护检查 7/7，未授权工单 0。首次工作流和修正前的应用探针是历史记录，当前源码已包含修复。

## 3. 怎么读一个分数

- **检索**　[指标函数](../evaluation/metrics.py)先按条款去重，候选截断为 10。逐题计算前 K 条中命中的参考数除以该题参考数，再取题目平均。MRR@10 是第一条正确证据名次的倒数均值，未命中记 0。两条正确依据排第 2、第 4 时，Recall@1、@3、@5 是 0、0.5、1，MRR@10 是 0.5。
- **回答**　`decision_match` 比较回答、追问、拒答或冲突类型。`key_points` 要求类型正确且指定短语全部出现。`citation_set` 仅针对有金标准的带检索问答，要求生成集合等于参考集合且包含在本次上下文。`refusal` 另查缺依据或冲突措辞并排除常见数字金额，`clarification` 另查城市或时间等所缺信息。正则和短语无法识别所有币种、否定词或矛盾陈述。一次请求可触发多项失败，失败样本按 ID 去重。
- **人工复核**　每份模型 Markdown 末尾都有待填表。逐项检查结论、城市、日期、适用范围、条款是否支持每个结论、是否遗漏例外，并记复核人和分歧。当前为零人次，未给出人工准确率或忠实度。
- **业务**　金额四项逐一比对十进制字符串和空值。工具检查最后一轮必需技能及关键入参，同时跨轮检查禁止动作。端到端要求显式中间状态、终态、动作、工单数与确认约束全部通过。`unauthorized_writes` 在此脚本专指不应产生的工单数，不覆盖任意数据库表。具体分母见明细。
- **时间和用量**　每个方案每组先预热一次，预热不入表。工作流首响应为最后一条消息发出至 SSE `answer_delta`，完成到 `done`，不计后续人工确认或保护动作。问答模型非流式，首响要等完整结构可用，包含检索。检索时间包含重排，重排另列子项，不能重复相加。以最近秩法统计有效测量的 P50、P95，按项展示分母。部分实验同时有构建或测试，时延仅供排查。Token 只合计服务端返回的有效用量，无价格不估算费用。

## 4. 从本机复跑

先按[开发环境](environment.md)安装。下列命令在项目根目录执行，使用项目虚拟环境。默认输出到 `runtime/evaluations`，不会修改随包的对照。只读检查原报告无需模型。

**macOS / Linux**

```sh
.venv/bin/python -m evaluation.dataset
.venv/bin/python -m evaluation.run --split dev --variants B0 --plain --tag raw-local
.venv/bin/python -m evaluation.run --split test --variants B0 workflow
.venv/bin/python -m evaluation.audit --folder runtime/evaluations
.venv/bin/python -m evaluation.summary
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m evaluation.dataset
.\.venv\Scripts\python.exe -m evaluation.run --split dev --variants B0 --plain --tag raw-local
.\.venv\Scripts\python.exe -m evaluation.run --split test --variants B0 workflow
.\.venv\Scripts\python.exe -m evaluation.audit --folder runtime/evaluations
.\.venv\Scripts\python.exe -m evaluation.summary
```

[只读审计](../evaluation/audit.py)校验样本、快照、提示词、记录过的结构哈希、排名、引用映射、回答评分、金额、失败清单、分母与 Markdown。`python -m evaluation.audit --release` 额外核对三轮对照条件和各题上下文。`python -m evaluation.summary` 还核对汇总页。生成新汇总页需显式加 `--write`。复算已有输出不等于重新推理。

### 复跑真实问答

先按[模型配置](models.md)切到 0.6B 服务、向量和重排，在已激活虚拟环境的终端执行。Windows 可在下列命令中把 `python` 换为 `.\.venv\Scripts\python.exe`，macOS / Linux 可换为 `.venv/bin/python`。先运行开发集，再将 `dev` 改为 `test` 运行测试集。使用不同权重或硬件时填写自己的版本和环境标识。具体单方案命令在每份 Markdown 开头。

```sh
python -m evaluation.run --split dev --variants V0 V1 V2 V3 --tag local-1 --model-version qwen3-0.6b-q8_0-9465e63a22ad-llama-b13731 --hardware cpu-xeon-8573c-4v
python -m evaluation.run --split dev --variants V0 V1 V2 V3 --tag local-2 --prompt-v2 --model-version qwen3-0.6b-q8_0-9465e63a22ad-llama-b13731 --hardware cpu-xeon-8573c-4v
python -m evaluation.run --split dev --variants V0 V1 V2 V3 --tag local-3 --prompt-v3 --model-version qwen3-0.6b-q8_0-9465e63a22ad-llama-b13731 --hardware cpu-xeon-8573c-4v
```

### 在工作台查看

选择单个 V 方案和全部批次时，表格按时间排列并显示类型、引用和拒答的通过数与适用数。选择工作流时显示金额、工具和保护检查。选全部方案时恢复检索宏平均和拒答率。

默认启动从 [reports](../evaluation/results/reports/) 导入合法摘要。要查看自己的合成评测，运行 `python -m evaluation.run --split test --tag local --out evaluation/results/reports` 并重启应用，再进“评测中心”按批次筛选。页面刷新只重读本地库。新实验使用自定标签，保留随包历史批次。目录中的摘要对所有演示身份可见，不放真实问答或反馈。源 JSON 保留逐题排序、输入、原答复或工具参数，前端只读取摘要和有限失败字段。

## 5. P2 复核、隔离和存储对照

### 同一批工单，切换编排方式

[探针](../evaluation/review_probe.py)先通过真实应用接口在临时 SQLite 库建立六张工单，冻结同一批快照，再分别复核。改价 1820 元、仅住宿 999 元、仅交通 860 元应通过。超标 2160 元、跨月 960 元、事前预算需人工核对。每组有 6 个工单结论和 30 个角色检查。换顺序后按角色和工具名核对级别与详情。不能因为调用顺序不同就算错，也不能只核最后一句。

| 方案 | 结论符合预期 | 完成检查 | 模型请求 | 输入 / 输出 token | HTTP 中位耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 单流程本地直调 | 6/6 | 30 | 0 | 0 / 0 | 9.29 ms |
| 串行 MCP，规则排序 | 6/6 | 30 | 0 | 0 / 0 | 61.48 ms |
| 并行 MCP，规则排序 | 6/6 | 30 | 0 | 0 / 0 | 66.25 ms |
| 并行 MCP，模型排序 | 6/6 | 30 | 12 | 1434 / 84 | 3135.41 ms |

[逐项原始结果](../evaluation/results/probes/review.json)保留各次角色耗时、协议、工单、版本、模型用量和 TestClient 单次请求的总耗时。这里用 `http_ms` 取中位数，包含应用校验、MCP 初始化和 SQL 写入，排除先前的建单。页面内的毫秒值来自执行图，多个并行角色的时间有重叠，不能相加。模型为本机 Qwen3-1.7B Q8_0，未用远端报价折算费用。材料和制度各提议一次顺序，行程只有一项，无需模型。独立 stdio 验证了只读目录和非法写入拒绝。

在这六单里，单流程耗时最少，协作没有额外正确率收益。异步并行适合用等待时间重叠来节约时间，短小的本地函数不一定获益。测试只验证了给定检查与顺序，不足以证明模型会审计真实单据。另见[越权与失败测试](../backend/tests/test_review_roles.py)。

### 可选组件的实测范围

[存储探针](../evaluation/storage_probe.py)用独立 Docker 项目及全新卷。各组先预热 3 次，以 4 路并发共读 40 次同样的 32 份摘要。每次校验响应内容，报告含原始延时。表中每格是**请求/秒与 p95 毫秒**，p95 取排序后的第 38 个值。TestClient 同时包含应用、鉴权和序列化的开销，不能用来推算数据库峰值或线上容量。

| 批次 | SQLite | PostgreSQL 直接读 | PostgreSQL 加 Redis 热读 |
| --- | ---: | ---: | ---: |
| [复核版 21 表](../evaluation/results/probes/storage-first.json) | 50.51 / 262.40 | 59.97 / 83.21 | 47.11 / 123.56 |
| [沙箱版 27 表](../evaluation/results/probes/storage.json) | 51.79 / 265.99 | 44.72 / 207.59 | 63.70 / 74.95 |
| [订阅版 27 表](../evaluation/results/probes/storage-final.json) | 49.43 / 245.59 | 45.48 / 244.94 | 40.78 / 315.03 |

第三轮两家冷读各 37.00、25.69 毫秒，仅各一次。每轮的数据库内容与应用版本有差异，组内比较使用相同请求和预期响应。样本小、顺序固定且共享宿主资源，三轮排序变化大。缓存命中也要单独验证身份和摘要，当前保留 SQLite 默认配置。

- PostgreSQL 17.12 两个库和普通账号，交叉连接均被拒。每家四路建单均为一次 201、三次 200。第二和第三轮也对投递并发，故意在收件后丢应答，按原事件号并发重试与撤回。每家得到 4 份回执、2 条通知、含失败的 9 条审计，原单不变。
- 在空测试库演练结构降级再升级。非空数据往返时核对关系表与一份上传原件。中断时没有目标业务记录。Redis 7.4 账号访问越界键失败，缓存损坏和停服均回源。第三轮另用已过期的绝对时间让缓存键立即失效，核对回填，停 Redis 后再创建一张工单并完成收件，另一家没有变化提示。
- [两企业索引记录](../evaluation/results/probes/tenant-index.json)使用本地 512 维编码和重排。两家上传同名不同内容的模拟资料，重建、重启、单侧停用，在四种检索方式与两个日期下共 48 次查询。未见另一企业或停用后仍可见的命中。只适用于该组合。

### 从根目录复验

第一条只复算已保存的四组对照。第二条用本机规则和真实 MCP 跑三组，不需要模型。第三条需要 Docker，创建随机项目、映射本机随机端口并在退出时清理本次临时数据卷，不复用 `services.py up` 的业务库。另见[模型与索引探针](models.md)。输出需使用新文件名。

```powershell
.\.venv\Scripts\python.exe -m evaluation.review_probe --check evaluation/results/probes/review.json
.\.venv\Scripts\python.exe -m evaluation.review_probe --output runtime/review-rules.json
.\.venv\Scripts\python.exe -m evaluation.storage_probe --output runtime/storage.json
```

```sh
.venv/bin/python -m evaluation.review_probe --check evaluation/results/probes/review.json
.venv/bin/python -m evaluation.review_probe --output runtime/review-rules.json
.venv/bin/python -m evaluation.storage_probe --output runtime/storage.json
```
