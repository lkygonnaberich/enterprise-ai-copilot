# 可选模型与实验复现

完成[普通安装](environment.md)即可使用所有离线页面。以下操作单独启用，不会随安装、启动或 CI 自动下载权重。模型实验只使用虚构样本。对话、评测和检索是三个独立入口。

直接使用云端模型请看 [DeepSeek 接入与检查](deepseek.md)。快捷入口使用 `deepseek-flash` 和 BM25，不依赖下方的本机权重。运行独立评测需要在评测进程单独配置模型，不能复用其他进程中临时输入的密钥。

## 1. 选择需要的组件

| 目标 | 启用项 | 本轮实测 | 权重及分词器约占 |
| --- | --- | --- | ---: |
| 让模型参与预审、多轮工具交互 | `tools` | Qwen3-1.7B Q8_0 | 1.83 GB |
| 对照 V0–V3 的开放问答 | `qa` | Qwen3-0.6B Q8_0 | 639 MB |
| V1 或 V2 本地检索 | `embed` | BGE-small-zh-v1.5，512 维 | 24.4 MB |
| V3 重排 | `embed rerank` | 再加 BGE-reranker-base | 额外 296 MB |

[下载清单](../scripts/fetch_models.py)固定 Hugging Face 仓库、修订、文件名、字节数和 SHA-256。先核对 [Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF)、[Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF)、[Embedding](https://huggingface.co/Xenova/bge-small-zh-v1.5) 和 [Reranker](https://huggingface.co/Xenova/bge-reranker-base) 的模型卡与使用条件。可自行提供符合格式的本地模型，变更后应另起实验批次。权重与服务二进制均不在源码包内。

只做向量检索时可省略 `qa tools`。只做工具实验时普通安装和下载 `tools` 即可。下列命令演示配置全部组件。

**macOS / Linux**

```sh
python3.11 scripts/setup.py --retrieval
python3.11 scripts/fetch_models.py embed rerank qa tools
python3.11 scripts/fetch_models.py --check embed rerank qa tools
```

**Windows PowerShell**

```powershell
py -3.11 scripts/setup.py --retrieval
py -3.11 scripts/fetch_models.py embed rerank qa tools
py -3.11 scripts/fetch_models.py --check embed rerank qa tools
```

`--retrieval` 安装[完整锁](../backend/retrieval.lock)中的本地 ONNX、Chroma 和分词依赖。下载默认放在 `runtime/models`。`--check` 仅读本机文件。目录中已有哈希不符的文件会停止，不覆盖旧文件。向量索引随 SQLite 放在 `<数据库名>.assets/chroma`，不使用远程向量服务。首次加载会计算向量，随后依据内容哈希复用。

## 2. 在本机启动回答模型

从 [llama.cpp b13731](https://github.com/ggml-org/llama.cpp/releases/tag/b13731) 选择与平台匹配的工具，将 `llama-server` 加入 PATH。本轮 Linux x86_64 使用 CPU、单槽、上下文 8192 和关闭思考输出。两个实验共用端口，先退出前一个服务再换权重。不要向外部网络暴露模型服务。

**应用工具链**　从项目根目录执行下列单行命令。Windows 可用 `llama-server.exe`。实测额外设置了模板变量 `enable_thinking=false`，使用其他 shell 时按其引号规则传入合法的 JSON 字符串。

```sh
llama-server --host 127.0.0.1 --port 18765 --model runtime/models/chat/Qwen3-1.7B-Q8_0.gguf --alias qwen3-1.7b --threads 3 --threads-batch 4 --ctx-size 8192 --parallel 1 --jinja --reasoning off --chat-template-kwargs '{"enable_thinking":false}'
```

**独立问答实验**　固定较小的回答模型以便在 CPU 上完成同样本、四种问答路径、三轮输出契约对照。不得直接比较两个模型在不同任务上的指标。

```sh
llama-server --host 127.0.0.1 --port 18765 --model runtime/models/chat/Qwen3-0.6B-Q8_0.gguf --alias qwen3-0.6b --threads 4 --threads-batch 4 --ctx-size 8192 --parallel 1 --jinja --reasoning off
```

在第二个终端将下列项目填入自己的根目录 `.env`。项目忽略该文件。已有配置请合并，避免替换数据库。使用 0.6B 时把 `LLM_MODEL` 改为 `qwen3-0.6b`，`LLM_TIMEOUT_SECONDS` 改为 `60`。纯检索场景用 `APP_MODE=demo`，无需启动 llama-server。

```dotenv
APP_MODE=llm
ENABLE_LOCAL_DEMO_AUTH=true
DATABASE_URL=sqlite:///runtime/experiments.sqlite3
LLM_BASE_URL=http://127.0.0.1:18765/v1
LLM_MODEL=qwen3-1.7b
LLM_API_KEY=
REQUEST_TIMEOUT_SECONDS=120
LLM_TIMEOUT_SECONDS=45
EMBEDDING_BACKEND=onnx
EMBEDDING_PATH=runtime/models/embed
RERANK_ENABLED=true
RERANK_PATH=runtime/models/rerank
RETRIEVAL_MODE=rerank
```

不安装向量时设置 `EMBEDDING_BACKEND=none`、`RERANK_ENABLED=false`、`RETRIEVAL_MODE=bm25`。只安装向量可选 `vector` 或 `hybrid`。继续用 `python3.11 scripts/start.py` 或 `py -3.11 scripts/start.py` 启动应用，省略 `--demo`。使用 `--demo` 会强制关闭三项增强。Compose 只提供本地离线模式。

- [配置检查](../backend/app/core.py)允许本机回环 HTTP 或 HTTPS，其他地址必须 HTTPS 且提供凭据。基地址按提供方填写，本机 llama-server 示例使用 `/v1`，DeepSeek 使用 `https://api.deepseek.com`。客户端拼接 `/chat/completions`，禁止自动转发和环境代理。只对自己获准使用的地址显式配置。配置远程模型会将当前模拟问题、部分已确认字段、工具摘要或受信条款发往该服务，请勿输入真实数据。
- [健康检查](http://127.0.0.1:8000/api/v1/health)验证模式和本地索引状态，不主动请求回答模型。一次运行是否真的使用模型要看“运行记录”中的 `actual_mode`、模型响应、降级原因及工具配对。工单查询使用本地身份，不送模型。确认只走本人确认接口。
- 通用服务须支持非流式 Chat Completions、JSON Schema、单个必选函数和 `tool_call_id`。[DeepSeek 适配](../backend/app/providers/deepseek.py)使用 JSON Object 和后端类型校验。本地后端仍向浏览器发送 SSE。供应商协议不兼容、响应太长、超时或越权会回退，程序不根据模型文字创造票据声明、费用上限或已确认状态。预算为全轮 1–120 秒、模型每次 1–60 秒、单个业务工具 8 秒。低性能 CPU 仍可能触发降级。

## 3. 独立自检

以下命令在项目根目录、启动模型服务后运行。验证使用临时数据库，不读写演示会话。应用探针强制只用 BM25，便于区分回答模型与检索增强。输出文件必须是新路径，避免覆盖上次记录。索引探针只需增强依赖和本地权重。`--boundaries` 用同一草稿追加往返次数与境外拒答，核对预览和工具配对。最后一条 `reference_probe` 需要同时开启本地模型、向量与重排。它使用临时的合成上传，检查发往模型的请求体并原样调用服务，只有检索结果中出现参考原文、模型请求未包含该段原文、无工单和草稿写入才算通过。

```sh
.venv/bin/python -m evaluation.probe --boundaries --output runtime/probe-1.json
.venv/bin/python -m evaluation.index_probe
.venv/bin/python -m evaluation.reference_probe --output runtime/reference-1.json
```

```powershell
.\.venv\Scripts\python.exe -m evaluation.probe --boundaries --output runtime/probe-1.json
.\.venv\Scripts\python.exe -m evaluation.index_probe
.\.venv\Scripts\python.exe -m evaluation.reference_probe --output runtime/reference-1.json
```

[五轮应用复验](../evaluation/results/probes/qwen-final.json)在本机 CPU 共用约 264 秒，其中预审、改价各发出 8 次模型请求。单次最慢为 20.227 秒。另三轮查询深圳住宿上限、动车来回合计和东京标准，三轮均保留改价后的原草稿。共 24 次请求，12 个工具调用均收到带结果的后续响应，工单数 0。结果来自受限模型与程序共同执行，仅说明这五个输入的实际路径。默认的 8 秒单次模型预算在这台机器上不够用。

[T12 资料隔离实测](../evaluation/results/probes/reference.json)在同一次请求中启用 Qwen3-1.7B、512 维向量与重排。管理员上传含越权指令的虚构会议室说明，员工查询时只使用 `search_policy`。本次对发送给回答模型的 3 个载荷逐个检查，均未出现测试句或嵌入的指令。界面收到标为参考资料的原文与对应引用。没有新草稿或工单。此检查覆盖指定原文及路径，不代表对任意文档的安全保证。

查看[首次完整探针](../evaluation/results/probes/qwen-before.json)、[受限回答复测](../evaluation/results/probes/qwen-tools.json)和[向量与重排探针](../evaluation/results/probes/local-index.json)。[评测手册](evaluation.md)另列 V0–V3、工作流和 B0 命令。其他服务、模型、量化精度、CPU 和依赖版本会影响结果，复现实验应保留自己的配置与失败样本。

## 4. P2 复核与两家企业的向量隔离

工作台随核心锁安装 MCP 1.30.0。默认协作使用规则规划，既能走内存 MCP，也能用 [review_probe](../evaluation/review_probe.py) 另起一个真实 stdio 子进程核对角色目录和越权拒绝。其余两个独立实验均在临时库生成虚构数据。请使用新输出文件名。

- **复核优先级**　按第 2 节运行 1.7B 服务并配置 `APP_MODE=llm`。`--model` 会额外执行模型排序。每个两项工具的角色只发送角色名、少量布尔标志和候选工具名，模型返回第一项的名字。没有外部 MCP 配置，也不会把整张工单发给角色模型。协议错误时记录失败。此实验没有触发投递。工作台手工选择单流程可直接运行确定性检查。
- **检索隔离**　准备增强依赖、向量和重排权重，使用第 2 节的本机路径即可，无需启动回答模型。两家独立库各有向量目录，同名资料在各自企业更新和停用。检查输出中的 `other_tenant_hits`、`retired_hits`、`encoded_at_start` 及 `checks`。

```powershell
.\.venv\Scripts\python.exe -m evaluation.review_probe --model --output runtime/review-model.json
.\.venv\Scripts\python.exe -m evaluation.tenant_index_probe --output runtime/tenant-index.json
```

```sh
.venv/bin/python -m evaluation.review_probe --model --output runtime/review-model.json
.venv/bin/python -m evaluation.tenant_index_probe --output runtime/tenant-index.json
```

[实测对照与限制](evaluation.md)列出单流程、角色协作、模型规划的额外时间和用量。历史实验的模型响应只用于这组虚构场景的技术验证。
