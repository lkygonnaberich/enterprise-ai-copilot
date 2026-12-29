# 在差旅助手中使用 DeepSeek

本机已按[安装说明](environment.md)完成安装时，只需准备一把 **DeepSeek 官方 API Key**。使用 [DeepSeek 开放平台](https://platform.deepseek.com/api_keys) 创建密钥，并在平台确认账户可用额度。聊天与协作复核可能产生多次模型请求，按[官方用量规则](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)计费。仅输入虚构的行程和金额。

## 1. 第一次接入

从项目根目录启动。看到提示后在终端粘贴密钥，按回车。输入时屏幕不会显示字符，临时输入的密钥不会写入配置文件。启动本地工作台、登录和查看健康状态均不会调用模型。

**Windows PowerShell**

```powershell
py -3.11 scripts/start.py --deepseek
```

**macOS / Linux**

```sh
python3.11 scripts/start.py --deepseek
```

打开 [DeepSeek 工作台](http://127.0.0.1:8001)，用演示员工体验。Ctrl+C 停止服务。端口已占用时可追加 `--port 8101`，访问地址也改为 8101。请勿同时运行两个使用同一实验库的服务。

| 入口 | 模型与检索 | 默认位置 |
| --- | --- | --- |
| `scripts/start.py --demo` | 本地规则和 BM25，离线 | [8000](http://127.0.0.1:8000)，默认库 `runtime/copilot.sqlite3` |
| `scripts/start.py --deepseek` | DeepSeek 官方服务的 `deepseek-flash`，本地 BM25 | [8001](http://127.0.0.1:8001)，独立库 `runtime/deepseek.sqlite3` |
| `scripts/start.py` | 从环境和 `.env` 读取通用配置 | 默认端口 8000，见[高级配置](environment.md) |

两个快捷选项互斥。模型版从空库开始，8000 的历史不会自动转到 8001。两版都仅监听本机。模型版继续使用本地模拟身份、受信制度、逐晚计算及本人确认。无需安装模型权重，向量检索与重排保持关闭。

**可选的单次检查。** 如果想先核对凭据，以下命令会向官方接口发送一次“深圳住宿上限是多少？”的意图识别请求，然后退出。会产生模型用量。命令不打开工作台，不建业务库，不测试多轮工具。临时输入的密钥只在该进程有效。

| Windows | macOS / Linux |
| --- | --- |
| `py -3.11 scripts/start.py --deepseek --check` | `python3.11 scripts/start.py --deepseek --check` |

## 2. 判断模型是否真正参与了回答

1. [健康检查](http://127.0.0.1:8001/api/v1/health)应显示 `actual_mode=llm`、`model=deepseek-flash` 和 `retrieval=bm25`。此时只验证了本地配置和索引。
2. 在新会话输入 `深圳出差3天2晚，每晚650元，高铁往返共860元，能报多少？`。已知支出 2160 元，预计标准内 1000 元，超标 300 元，交通待核 860 元。
3. 继续发 `酒店改为每晚480元。`。预计标准内变成 960 元，超标归零，交通仍待核 860 元。打开这条回复的 **执行记录 → 模型请求**，检查来源为“模型实测”、状态成功、工具有“已配对”且没有降级提示。也可在 **运行记录 → 模型调用** 查看。
4. 想观察上下文隔离，可插问 `去武汉住酒店每晚最多能报多少，报销时要提供哪些材料？`。应同时看到武汉每晚 380 元和报销材料两条依据，执行记录只有 `search_policy` 这一项业务工具。深圳草稿仍为第 2 版。
5. 继续发 `高铁是二等座，普通票据齐了。`，预计标准内 1820 元，超标和交通待核都为 0。票据只是用户声明，工单仍为 0 张。还需补齐行程、申报范围并另行确认才可创建模拟工单。

**区分三类结果。** 聊天可能在降级后仍给出正确金额，核对接口应看请求来源、状态和降级原因。`needs_info` 表示本轮还缺业务信息，`out_of_scope` 表示系统没有按差旅任务受理该问题。遇到后者时先用上面的完整示例验证，再检查[意图识别与主题](../backend/app/agents/extract.py)。两种状态都不能单独说明密钥失效。查询本人工单直接使用本地身份，不请求模型。

下图是 Windows 实际浏览器加载生产构建后的**模拟协议测试**。调用次数、耗时和 Token 数均来自测试环境。连接自己的服务后应看到“模型实测”。历史 Qwen 报告不能用于证明 DeepSeek 的准确率。

![模拟改价后的执行记录及工具配对](images/deepseek-simulated.png)

## 3. 保存配置或换模型

快捷启动按顺序读取当前进程的 `DEEPSEEK_API_KEY`、项目根目录 `.env` 的同名字段、交互终端的隐藏输入。不会自动使用其他平台的 `LLM_API_KEY`。如果希望每次启动免输入，可在本机 `.env` 新增下列一行，等号右侧填入自己的密钥。已有配置只需合并这一项。

```dotenv
DEEPSEEK_API_KEY=
```

`.env` 是本机明文文件，项目已忽略它。不要把密钥发给聊天助手、写到 `.env.example`、Vue 源码、命令行参数或截图中。若密钥意外公开，在服务商平台撤销并更换。喜欢临时输入时不需要任何密钥文件。

**手动配置**适用于更换模型、使用其他实验库或运行[独立评测](models.md)。仅在需要时合并以下配置到本机 `.env`，不要覆盖已有库和凭据。

```dotenv
APP_MODE=llm
ENABLE_LOCAL_DEMO_AUTH=true
DATABASE_URL=sqlite:///runtime/deepseek.sqlite3
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
DEEPSEEK_API_KEY=
REQUEST_TIMEOUT_SECONDS=120
LLM_TIMEOUT_SECONDS=30
EMBEDDING_BACKEND=none
RERANK_ENABLED=false
RETRIEVAL_MODE=bm25
```

手动配置后运行 `py -3.11 scripts/start.py --port 8001` 或 `python3.11 scripts/start.py --port 8001`，不加快捷选项。确认需要的模型当前可用后可修改 `LLM_MODEL`，例如 `deepseek-v4-pro`。普通启动会优先读取进程中同名配置。官方地址下优先使用专用密钥，空缺时兼容原有的 `LLM_API_KEY`。接口路径由后端追加，基础地址无需写 `/chat/completions`。第三方代理不自动获取专用密钥。

## 4. 遇到问题

| 现象 | 检查与处理 |
| --- | --- |
| 启动时无法隐藏输入 | 自己打开 PowerShell、Windows Terminal 或系统终端运行。后台进程、空输入设备与管道请改用专用环境变量或本机 `.env`，缺少密钥时程序会直接退出 |
| 页面显示本地演示 | 检查当前网址、启动命令、模型名及密钥是否为空。改配置后重启 |
| 401 或 402 | 前者检查是否使用了有效的官方 API Key，后者检查账户可用额度 |
| 429、503 或超时 | 降低请求频率，稍后再试。单次模型上限 30 秒，快捷模式整轮预算 120 秒。不会自动切到其他供应商 |
| 400、422、空内容或结构无效 | 检查官方基础地址、模型名和协议。优先单次检查，再核对具体失败步骤。贴出脱敏错误码即可 |
| 网页能打开，但没有模型请求 | 先用上面的预审示例，确认看的是新会话的执行记录。健康检查不会验证账户和网络。模型请求不跟随重定向或隐式代理 |

[官方错误码](https://api-docs.deepseek.com/zh-cn/quick_start/error_codes/)说明认证、额度和限流。应用只保留错误类别与必要的请求摘要。

## 5. 代码怎么串起来

**为什么发一条消息会有多次请求？** 在上面的深圳改价示例中，正常完成模型路径时可看到 8 次模型请求。先判断意图、提取变化，接着 5 次分别提议当前允许的工具，最后选择表达方式。后端另行生成一份本地报告，所以执行记录中有 6 项业务工具。每个工具请求的 `tool_call_id` 在后续消息中对应一份工具结果。收到该后续请求的响应时，应用才标记“已配对”。实际次数随任务和故障位置变化。

**为什么提示“预计标准内 960 元”？** 第二版只把两晚的单价从 650 元改为 480 元。服务端按分逐晚核对上限，住宿合计 960 元，另有 860 元高铁往返合计，已知支出 1820 元。席别和票据未声明时交通部分保留为待核。插问武汉时只读制度，不把查询城市写入深圳草稿。可用[组合咨询测试](../backend/tests/test_policy_topics.py)离线复现，模拟模型会故意把部分咨询判成预审。

**怎么判断系统记住了什么？** 在空会话依次输入 `2026年9月30日住宿标准和高铁席别怎么规定？`、`深圳`、`2026年10月1日呢？`。补城市前刷新一次也可以。前后应分别看到 450 和 500 元，且两次都有 RAIL。服务端保存查询条件，每次重读有效条款。已经识别为制度咨询时，模型请求不附带旧草稿中的支出金额。[技术决策](decisions.md)说明接续追问的范围。

- [快捷入口](../scripts/deepseek.py)固定服务地址、模型名和实验库。普通启动由[配置加载](../backend/app/core.py)判断是否使用官方适配。
- [模型请求](../backend/app/providers/chat.py)复用现有 HTTP 客户端。[DeepSeek 适配](../backend/app/providers/deepseek.py)把输出约束和示例放入数据消息，使用 JSON Object。模型仍可能返回错误字段，所以[建议层](../backend/app/agents/advisor.py)继续用 Pydantic 核对类型、枚举、金额证据和工具编号。
- [工作流](../backend/app/workflows/graph.py)限定执行顺序。每次只开放当前所需的一项工具，后端核对返回参数，运行工具并把摘要与原调用编号传回。模型可接收模拟问题、本轮必要字段、受信条款和工具摘要。不能让模型创建工单或批准付款。
- [协议测试](../backend/tests/test_deepseek.py)通过内存 HTTP 模拟验证错误与成功路径。[浏览器测试](../frontend/e2e/p1.spec.ts)验证双端提示和工具配对。离线复跑命令见[进度](progress.md)。

官方协议参考 [首次调用](https://api-docs.deepseek.com/zh-cn/)、[JSON Output](https://api-docs.deepseek.com/zh-cn/guides/json_mode/)、[工具调用](https://api-docs.deepseek.com/zh-cn/guides/tool_calls/)和 [Chat Completions 参数](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/)。
