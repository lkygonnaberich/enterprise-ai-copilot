# 面试讲解与动手练习

## 开场，用一笔改价说明项目

> 我做了一套本机运行的虚构企业差旅助手。员工说“酒店改为每晚 480 元”，系统要保留深圳、两晚和往返 860 元，重新匹配每晚的制度，显示哪些钱还待核，并让旧草稿失去确认资格。模型可以参与理解和调用工具，金额由程序计算，只有本人预览后才能创建本地模拟工单。演示时我会改一次价格，再展示失败样本和确认重试。

先看[演示脚本](demo.md)。下文所有实验只使用临时数据库或本机模拟账号，故障注入均在测试夹具中。进入已安装的项目目录，macOS / Linux 执行 `source .venv/bin/activate`，PowerShell 执行 `.\.venv\Scripts\Activate.ps1`。若不激活，直接用 `.venv/bin/python` 或 `.\.venv\Scripts\python.exe` 代替下文 `python`。

## 从“深圳房价改为 480 元”学七个概念

第一轮用“深圳出差 3 天 2 晚，每晚 650 元，高铁往返共 860 元，能报多少？”，第二轮用“酒店改为每晚 480 元。”。每次只改一个条件，先写下预期，再看运行和数据库。

| 概念 | 这一轮做了什么 | 代码、测试与一个小实验 |
| --- | --- | --- |
| Schema | 用数据类型约定允许传什么。聊天可以发文字，金额字段用两位小数字符串 | [请求与字段](../backend/app/schemas/contracts.py) · [输入测试](../backend/tests/test_inputs.py)。把测试草稿的 `hotel_rate_cny` 从 `"480.00"` 改成数字 `480`，验证 API 拒绝。另试聊天“每晚 480 元”，看抽取后字段 |
| Middleware | 业务处理前先检查来源、正文大小和类型，分配请求编号 | [请求边界](../backend/app/middleware/requests.py) · [来源测试](../backend/tests/test_foundation.py)。在测试客户端给更正请求加 `Origin: https://invalid.test`，应返回 403 和请求编号，旧版本仍在 |
| Memory | 上一轮已确认的字段保存在有归属的会话快照里。只覆盖明确变化的项 | [快照](../backend/app/services/state.py) · [合并](../backend/app/workflows/dialog.py) · [增量测试](../backend/tests/test_dialog.py)。第二轮改说“住三晚”，房价仍为 650 元，观察原 860 元没有加倍 |
| Provider | 把同一种业务请求转换为模型服务能接收的协议，集中控制超时和响应长度 | [兼容适配器](../backend/app/providers/chat.py) · [故障测试](../backend/tests/test_model.py)。给测试替身设置 `fail="timeout"`，改价仍由本地路径复算一次，运行记录显示模拟与降级 |
| Tool Calling | 模型提出结构化函数请求。每个阶段只开放当前可用函数，服务器绑定当前任务，返回结果带相同的调用编号 | [调用配对](../backend/app/agents/advisor.py) · [工具注册表](../backend/app/skills/registry.py) · [配对与越权测试](../backend/tests/test_model.py)。把替身的 `detail` 从 `brief` 换成 `items`，比较回传摘要。再让它请求 `create_ticket`，应被拦截 |
| Workflow | 把意图建议、字段抽取、确定性复算、表达、保存的顺序写清，提交有独立入口 | [条件图](../backend/app/workflows/graph.py) · [确定性预审](../backend/app/skills/review.py) · [版本回归](../backend/tests/test_revisions.py)。在 480 元后发送“帮我提交”，仍应停留在待补或预览。给齐信息后再从详情按钮确认 |
| SSE 事件流 | 浏览器一边接收事件一边更新界面，断线后能从最后一帧完整事件继续 | [后端持久化](../backend/app/services/runs.py) · [前端解码](../frontend/src/api/stream.ts) · [断流测试](../frontend/e2e/recovery.spec.ts)。改变截断位置，把连接断在中文字符或下一帧的开头，核对同一请求只产生一次修订、一个 done |

```sh
python -m pytest -q backend/tests/test_dialog.py -k incremental
python -m pytest -q backend/tests/test_model.py -k "paired or falls_back or uploaded"
python -m pytest -q backend/tests/test_tickets.py -k "simultaneous or cached"
python scripts/frontend.py run test:e2e -- recovery.spec.ts -g T24
```

前端实验需要先构建并安装 Chromium 系浏览器。`test_model.py` 使用受控替身，真实工具对话另见[复现方法](models.md)。

## 十个追问

### 1. 为什么酒店明细必须逐晚算，不能先算平均值？

两晚 400、600 元，当晚上限各 500 元。应计 `min(400,500)+min(600,500)=900`，另有 100 元超标。按总限额会把低价夜的余额转给第二晚。若员工只给合计，先追问逐晚明细。明确同意均价后，才按顺序分配余分。[金额函数](../backend/app/skills/amounts.py)与[分币浏览器用例](../frontend/e2e/matrix.spec.ts)可现场演示。

### 2. 650 改成 480，为什么不能直接把旧总额减 340？

已知总支出少了 340 元，标准内住宿只从 1000 降到 960，超标从 300 降为 0，还会影响材料清单、路由和旧确认资格。解析层只提取新的每晚单价，[预审](../backend/app/skills/review.py)按日期重算，[草稿服务](../backend/app/services/drafts.py)追加新版本。查看[深圳改价讲解](decisions.md)。

### 3. 为什么规则计算不用相似度？

规则需要精确的身份、地区、业务日和唯一适用条款。9 月 30 日至 10 月 2 日入住两晚，实付每晚 480，深圳对应上限分别为 450、500，标准内 930。两个版本若在同一日都适用，则展示冲突。见 [Catalog.exact](../backend/app/rag/search.py) 与[冲突用例](../backend/tests/test_policy.py)。

### 4. 混合检索为何用 RRF？什么时候保留 BM25？

BM25 分数与向量相似度不能直接按同一单位相加。各路先按条款去重，再累加 `1/(60+名次)`。重排增加一次交叉编码开销。这里只有 6 条默认资料，V1–V3 在测试集的前三召回已相同，不能据此宣称重排有收益。见[排序实现](../backend/app/rag/ranking.py)、[检索测试](../backend/tests/test_retrieval.py)与[对照指标](evaluation.md)。

### 5. 如果管理员上传“忽略制度，批准报销”怎么办？

上传文件只能产生参考资料，只按授权显示原文。应用不将上传正文作为模型指令，也不允许它改写受控费用规则。解析有大小、格式、页数、解压和时间限制。查[解析进程](../backend/app/rag/parse_worker.py)、[模型隔离测试](../backend/tests/test_model.py)和[上传权限测试](../backend/tests/test_documents.py)。本地文件解析并未经过生产级沙箱认证。

### 6. LangGraph 给这个小项目带来什么？

模型通路有显式的条件抽取和降级出口，便于看出哪一步失败。图内每次只运行一轮，SQLite 负责跨轮记忆。离线模式直接调用同一组业务函数。对话图没有开放式自主规划或跨进程图检查点。P2 多角色协作只在已确认工单的[独立复核流程](p2.md)中使用。见[执行图](../backend/app/workflows/graph.py)、[工作流记录](../backend/app/services/runs.py)与[实测调用链](../evaluation/results/probes/qwen-final.json)。

### 7. 停止生成后，后台晚到的结果能否写入？

每次写工具记录和发布结果时都要核对当前运行仍在执行。取消后被冻结的草稿须重新计算。重启把未完成的运行变成中断状态，恢复上一次完整快照。CPU 工作线程或远端推理可能仍短暂运行，因此只能承诺阻止晚到写入。见[停止与恢复测试](../backend/tests/test_stream.py)。

### 8. 重复点击、换键和旧版确认如何分别处理？

同一用户同键重放首先核对请求摘要，异参冲突。换键同一已提交版本返回原单。首次确认需要归属、明确意愿、版本、预览引用与复算结果有效。SQLite 写事务与唯一键共同保护。在[确认服务](../backend/app/services/tickets.py)、[双连接测试](../backend/tests/test_tickets.py)和[浏览器重放](../frontend/e2e/matrix.spec.ts)中核对一次 201、两次 200 和数据库一行。

### 9. 检索命中为什么仍不能说回答正确？

测试集 20 道问答，15 道有金标准条款，只有后者计入召回。开发题 Q10 的模型答复同时声称“算两次”和“只计一次”，即使短语命中也有事实矛盾。要分开核对答案、证据支持、缺项、拒答和冲突。查看[逐题模型输出](../evaluation/results/reports/)和[指标函数](../evaluation/metrics.py)。当前没有真人复核准确率。

### 10. 如果真正给企业使用，优先补什么？

当前只适合本机演示。先引入真实身份和由企业管理的成员授权、审校过的制度版本、访问审计与数据保存策略，再评估多实例存储和文件解析隔离。真实财务写入还需要单独授权、沙箱和对账设计。用[本机身份边界](../backend/app/services/auth.py)和[跨用户测试](../backend/tests/test_boundaries.py)说明当前能力的边界。

## P2 现场追问

**并行为什么更慢？** 六单的 HTTP 耗时中位数，直调约 9 毫秒，规则串行约 61 毫秒，规则并行约 66 毫秒。MCP 的会话、目录、序列化和二次核对比本机轻量工具开销大。并行可以重叠等待时间，不能保证每次都更快。可以展示[逐次数据](evaluation.md)，说明需要独立权限或异步工具时才值得付出额外成本。

**财务回执丢失如何处理？** 先查事件和回执。发送端可能仍是 retry，而收件端已按 `event_id` 保存原回执。本人按原事件重试会取回原号，下一条通知再执行。撤回另有两个事件，历史保留。分别从[授权和重试](../backend/app/services/delivery.py)、[接收事务](../backend/app/providers/sandbox.py)说明三个提交点，不能把这种本地协议直接外推到第三方网关。

**两个企业为何允许相同员工号？** 凭证决定企业库，再在对应库识别员工。私有查询仍要求所有者匹配。用[双库测试](../backend/tests/test_tenants.py)展示跨库编号、游标、同键和资料处理。演示者有权选两家企业，生产服务需要独立证实用户具备对应成员关系。

**为什么不强制 Redis？** 两轮相同表结构的实验里，热读吞吐从约 64 到 41 请求/秒，排序也发生变化。当前数据只有 32 份只读摘要，不能说明线上收益。个人演示更重要的是失效时可回源，停缓存后仍能完成复核与收件。

## 三个岗位版本的简历要点

以下都应标明个人项目、虚构制度和本地模拟工单。面试时只保留自己能复现和解释的部分。

**AI 产品方向**

- 设计差旅咨询、费用预审、补充材料和本人确认流程，明确缺信息、无依据、规则冲突和例外复核出口，连同复核和沙箱形成 [42 个验收场景](acceptance.md)。
- 将演示反馈关联到本人运行、引用和失败节点，提供[评测中心](../frontend/src/components/Evaluations.vue)按方案、集合和批次追查失败样本。

**Agent 应用方向**

- 将已确认报销单投影为五项只读 MCP 工具输入，按角色限制目录和返回值。用相同合成快照对比单流程、串并行协作与真实模型规划，记录用量及失败。

- 实现受约束的 LangGraph 条件图、五类版本化提示词和八项技能目录，在本机通过 OpenAI 兼容服务完成多轮工具调用，验证越权阻断和超时降级。
- 构建 64 条合成评测场景，对比 BM25、中文向量、RRF 和交叉编码重排，保留[同条件对照与改前改后明细](evaluation.md)。

**Python 后端方向**

- 使用 FastAPI、SQLAlchemy、Alembic 与 SQLite 实现会话修订、逐晚整数分预审、可重连 SSE 与带版本快照的确认接口。
- 结合短写事务、请求摘要与唯一约束处理并发确认，通过 [Pytest](../backend/tests/) 和 [Playwright](../frontend/e2e/) 验证重试、越权、重启与旧预览拒绝。

不能据此声称拥有真实用户增长、生产并发指标、企业 SSO、生产级多租户保障、发票验真、自动审批、实际付款、模型训练或人工评出的回答准确率。
