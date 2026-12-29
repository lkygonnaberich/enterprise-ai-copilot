# Enterprise Copilot · 差旅助手

[![Ubuntu 和 Windows 离线检查](https://github.com/lkygonnaberich/enterprise-ai-copilot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lkygonnaberich/enterprise-ai-copilot/actions/workflows/ci.yml)

**查到出差当晚的制度，改一项费用看清差额，再由本人确认一张可追溯的本地模拟工单。**

`0.4.0 · P2`　[从工单到复核与撤回](docs/p2.md) · [90 秒演示](docs/demo.md) · [实测与失败样本](docs/evaluation.md) · [架构](docs/architecture.md) · [讲解与面试](docs/interview.md) · [验收记录](docs/progress.md)

在项目根目录按下方命令启动，打开 [工作台](http://127.0.0.1:8000)。Windows 首次运行 `py -3.11 scripts/setup.py`，以后只需 `py -3.11 scripts/start.py --demo`。支持 Docker Compose。日常离线演示不需要 API Key、模型或独立数据库服务。

[0.4.0 升级复验](docs/compatibility.md)含新旧版本对比、跨日处理、真实窄屏截图及复现命令。使用旧数据库前请先备份。

**接入 DeepSeek**　安装后在 Windows 运行 `py -3.11 scripts/start.py --deepseek`，macOS / Linux 运行 `python3.11 scripts/start.py --deepseek`。按提示隐藏输入 API Key，打开 [8001 工作台](http://127.0.0.1:8001)。问题和必要上下文会发往官方模型服务并按用量计费。独立实验库不会自动读取离线会话。首次调用、单次检查与常见错误见 [DeepSeek 接入指南](docs/deepseek.md)。

**先试这一句**　`深圳出差 3 天 2 晚，每晚 650 元，高铁往返共 860 元，能报多少？`

![Chromium 运行截图，深圳两晚超标 300 元，交通待核 860 元](docs/images/expense-review.png)

## 两种启动方式

如果尚未下载源码，先在 Windows PowerShell、macOS 或 Linux 终端执行以下命令。已有源码时，直接在项目根目录选用本机开发或 Docker Compose。

```sh
git clone https://github.com/lkygonnaberich/enterprise-ai-copilot.git
cd enterprise-ai-copilot
```

### 本机开发

使用 Python 3.11 和 Node.js 24（带 npm）。进入项目根目录。首次安装需要网络或完整包缓存。日常启动只运行第二条，Ctrl+C 停止。安装脚本自动创建 `.venv`，检查 SQLite 和时区，按 Python 与 npm 锁文件安装，完成类型检查和构建。

**Windows PowerShell**

```powershell
py -3.11 scripts/setup.py
py -3.11 scripts/start.py --demo
```

**macOS / Linux**

```sh
python3.11 scripts/setup.py
python3.11 scripts/start.py --demo
```

### Docker Compose v2

使用 Docker Engine 或 Docker Desktop。首次运行 `docker compose up --build -d --wait` 下载依赖并构建。镜像构建后即使离线也可以用以下命令再启动和停止。数据保存在独立命名卷。

```sh
docker compose up --no-build -d --wait
docker compose stop
```

两种路径都提供 [工作台](http://127.0.0.1:8000)、[健康状态](http://127.0.0.1:8000/api/v1/health) 和 [OpenAPI](http://127.0.0.1:8000/openapi.json)。同时只选一种占用 8000 端口。如本机 8000 已占用，给 `scripts/start.py --demo` 追加 `--port 8765`，访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)。容器端口、可信代理 CA、备份和测试浏览器见[环境手册](docs/environment.md)。[模型与检索增强](docs/models.md)另行开启。

## 跟着走一遍

首页的三张示例卡只会填入输入框。可以先改文字，再按 Enter 发送。以下操作在同一会话里完成，示例按上海业务日 2026-12-27 的制度计算。

1. 发送“深圳住宿上限是多少？”点击 **TRAVEL v2.1** 查看第十二条、生效区间和原文。另问“2026 年 9 月 30 日在深圳住一晚，上限多少？”即可查到旧版 450 元。
2. 发送“深圳出差 3 天 2 晚，每晚 650 元，高铁往返共 860 元，能报多少？”展开 **查看逐晚公式**，逐晚核对 500 元上限与 150 元超标额。交通费先待核。
3. 先发“酒店改为每晚 480 元。”再发“高铁是二等座，普通票据齐了。”对照下表，观察只改房价和补齐交通条件的不同影响。
4. 发送“2026 年 12 月 20 日去深圳做项目验收，当天入住，22 日退房返回。去回当天坐高铁，只报这两项，帮我提交。”打开 **预览草稿** 核对金额、范围及材料。此时仍是零张工单。点击 **确认创建工单** 后进入待审核，刷新 **业务工单** 可见同一编号与提交时的依据。
5. 发送“东京住宿标准是多少？”系统会说明缺少境外制度，不会套用境内金额。

| 同一笔费用（元） | 已知支出 | 预计标准内 | 超标 | 待核 |
| --- | ---: | ---: | ---: | ---: |
| 两晚各 650，高铁往返共 860 | 2,160.00 | 1,000.00 | 300.00 | 860.00 |
| 只改每晚 480 | 1,820.00 | 960.00 | 0.00 | 860.00 |
| 再补二等座和普通票据声明 | 1,820.00 | 1,820.00 | 0.00 | 0.00 |

第一轮的 1,860 元需要同时满足二等座和有效票据两个条件。实付已知的部分始终满足 `已知支出 = 预计标准内 + 超标 + 待核`。[查看原文](docs/images/policy-citation.png) · [窄屏逐晚公式](docs/images/nightly-mobile.png)

## 两个独立练习

- **跨月住宿**　新建对话，发送“2026 年 9 月 30 日入住深圳，10 月 2 日退房，每晚 480 元，只报住宿。”逐晚打开两条依据，第一晚上限 450，第二晚上限 500。实付 960、预计标准内 930、超标 30。入住区间单独用于计费，申请还需实际行程、事由和声明。
- **事前申请**　新建对话，发送“下周一从长沙到上海出差 3 天，做项目验收。”再补“预算 1800 到 2300 元。”日期随运行当天变化，可在表单修改、保存或取消。系统不虚构车票价格。

从表单改价时，聊天会保留当时的回答，更新卡片显示当前版本与金额。隔日继续未提交的申请时，请按提示重算并重新预览。已提交工单仍保留原申请日。可对照[改价截图](docs/images/draft-after-edit-mobile.png)与[跨日截图](docs/images/draft-recheck-mobile.png)。

## 从工单继续体验 P2

在 **业务工单** 打开上面的 1820 元报销，选择 **进入协作复核**。空库也可以在 **协作复核 → 填入深圳示例** 后发送，核对预览并确认创建工单。

1. 依次点 **单流程对照** 和 **运行协作复核**。展开角色，看制度、金额、材料和行程检查的输入限制与耗时。点 **编辑流程** 可以拖动或用箭头排序、切换串并行、保存和恢复版本。改图后需重新复核。
2. 在最新版通过后点 **预览模拟投递**。核对编号、金额和收件范围，另行确认，查看两张回执。点铃铛看站内通知，可在另一窗口开启实时提醒。再撤回并查看审计记录。工单仍待审核。
3. 从左下角切到青禾制造。两家企业即使使用相同员工号，工单和通知也分库存放。切回海岚科技可查看原单。[窄屏流程图](docs/images/review-mobile.png) · [沙箱回执](docs/images/sandbox.png) · [站内通知](docs/images/inbox-mobile.png)

![三角色通过只读 MCP 工具复核深圳工单，与同版单流程对照](docs/images/review-workflow.png)

[六张合成工单对照](docs/evaluation.md)中，单流程、规则串行、规则并行与模型规划均符合 6/6 项预期，单流程耗时最短。日常使用保留 SQLite，复核按需触发。双 PostgreSQL 库与 Redis 仅供[可选迁移与并发实验](docs/environment.md)，缓存只存评测摘要。

## 七个页面和能力边界

| 页面 | 可以操作什么 |
| --- | --- |
| 智能对话 | 询问制度、准备出差预算、报销预审与更正、确认前核实、反馈。未补齐时先追问一个关键项 |
| 制度知识库 | 打开原文和日期、切换检索路径看排名。切换到知识管理员可上传 Markdown、TXT、文本 PDF、DOCX，更新版本、重建索引或停用。上传只作参考 |
| 业务工单 | 编辑、取消、重新计算与确认草稿，查看提交时的原文、逐晚公式和待审状态 |
| 协作复核 | 私有流程编辑、三角色只读 MCP、同版对照、本人二次确认、财务沙箱回执与撤回。右上角铃铛可看本人收件和实时提醒 |
| 运行记录 | 按本人会话、反馈和失败筛选，查看节点、入参摘要、工具耗时、引用和降级位置。[实际反馈截图](docs/images/feedback.png) |
| 技能目录 | 从后端注册表读取 8 个技能与输入输出契约。5 项允许模型在指定步骤请求，创建工单只允许本人确认接口 |
| 评测中心 | 查看随包历史报告，按集合、批次、方案及失败环节对照。[实测界面](docs/images/evaluation.png) |

默认 `--demo` 和 Compose 使用本地规则、中文 BM25、受控模板和 SQLite。可选模型路径使用 OpenAI 兼容服务、LangGraph 条件图与受限工具调用。向量和重排独立开关，使用本地 ONNX、Chroma 与 RRF。故障可降级到已启用的较简单路径。服务当前状态、某一轮实际执行、历史模型评测分开标注。

## 如何验证

首次安装完成并备好 Chromium、Chrome 或 Edge 后，在本机执行全套离线回归。自动测试使用临时库，模型故障为明确标注的模拟。

| 任务 | Windows PowerShell | macOS / Linux |
| --- | --- | --- |
| 后端、契约、前端、生产构建和双端浏览器 | `py -3.11 scripts/verify.py` | `python3.11 scripts/verify.py` |
| 跑测试集的 B0 与确定性工作流 | `.\.venv\Scripts\python.exe -m evaluation.run --split test` | `.venv/bin/python -m evaluation.run --split test` |
| 核对已保存的实验与分母 | `.\.venv\Scripts\python.exe -m evaluation.audit --release` | `.venv/bin/python -m evaluation.audit --release` |
| 复算 P2 角色和用量对照 | `.\.venv\Scripts\python.exe -m evaluation.review_probe --check evaluation/results/probes/review.json` | `.venv/bin/python -m evaluation.review_probe --check evaluation/results/probes/review.json` |
| 核对源码发布清单 | `py -3.11 scripts/package_source.py` | `python3.11 scripts/package_source.py` |

[64 条合成场景](evaluation/data/cases.jsonl)按场景族划分为 21 条开发样本和 43 条测试样本。首次工作流通过 19/21 与 40/43，修复后两组回归均通过，其中 23 条金额样本四项精确匹配。测试错误已被用于修复，结果只说明当前样本回归。Windows 本次重跑了 B0、确定性工作流和无模型的三组复核。试问“去上海出差，住宿标准和高铁席别的规定分别是什么？”，可[分别查看两条依据](docs/images/combined-policy-mobile.png)。原包保留 V0–V3、[1.7B 五轮真实应用调用](evaluation/results/probes/qwen-final.json)与[512 维索引复用](evaluation/results/probes/local-index.json)的历史记录。检索覆盖不保证模型答对，详见[评测口径与失败样本](docs/evaluation.md)。

## 适用范围与数据

仅用于虚构企业的境内单人差旅学习。当前住宿覆盖深圳、上海、长沙、武汉，计价为含税人民币。仅接受模拟材料。普通票据为用户声明，无发票验真、OCR、实际审批、付款或外部消息。两家企业使用本机演示身份，不能充当生产租户认证。不要对公网开放演示身份。只在本人获准时配置模型服务，当前问题和必要上下文会发送到所配置的端点。

默认主库为 `runtime/copilot.sqlite3`，第二家首次登录时创建 `runtime/copilot.sqlite3.branch.sqlite3`。上传件与向量保存在各库的 `.assets` 目录。容器使用独立卷。**旧版升级前**先停服并备份两库、伴随文件和附件，先在副本上验证。停用资料不会抹去已经形成的历史快照。源码包只包含虚构制度、合成样本及核验过的演示报告，不包含口令、模型和本地运行数据。

[需求](docs/PRD.md) · [业务规则](docs/business_rules.md) · [深圳改价逐层解读](docs/decisions.md) · [接口](docs/api.md) · [数据库](docs/database.md) · [验收矩阵](docs/acceptance.md) · [交接与公开前检查](docs/preflight.md)
