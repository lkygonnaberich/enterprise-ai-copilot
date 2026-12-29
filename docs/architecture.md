# 系统架构与执行边界

实线为可在本机完成的流程，虚线为可选的模型、检索增强或报告缓存。两条路径使用同一套整数分计算、授权检查与业务事务。具体取舍见[技术决策](decisions.md)。

## 1. 模块边界

```mermaid
flowchart LR
  UI["Vue 工作台"] -->|HTTP 与 POST SSE| API["FastAPI /api/v1"]
  API --> Guard["身份、归属、请求 ID、输入校验"]
  Guard --> Scope["凭证绑定企业与数据库"]
  Scope --> Flow["Workflow 状态与版本"]
  Flow --> Agent["Agent 意图和增量建议"]
  Agent --> Demo["demo 规则抽取"]
  Agent -.-> LLM["P1 模型 Provider"]
  Flow --> Skills["白名单 Skill"]
  Skills --> Search["RAG 可见证据"]
  Skills --> Rules["精确规则与分项计算"]
  Source["knowledge 模拟条款"] --> Import["校验与版本导入"]
  Import --> DB[("各企业 SQLite 或 PostgreSQL")]
  DB --> Search
  DB --> Rules
  Search --> BM["BM25"]
  Search -.-> Vec["P1 Chroma 与重排"]
  Flow --> Repo["状态、草稿、事件存储"]
  Repo --> DB
  Scope -->|独立确认接口| Confirm["确认服务"]
  Confirm -->|短事务| DB
  Scope -->|本人已确认的工单| Review["私有流程与复核角色"]
  Review --> Read["角色专属只读 MCP 或本机对照"]
  Read -->|汇总并重检版本| DB
  Scope -->|另行预览和确认| Send["财务沙箱与站内通知"]
  Send -->|待发事件与回执| DB
  Scope -.->|只读评测摘要| Cache["可选 Redis"]
```

一个仓库、一个 Python 服务、一个 Web 工作台。默认进程内检索，无独立队列或外部推理服务。API 只转换 HTTP 和 SSE，业务状态由 Workflow 控制。费用计算可以直接给结构化参数做单测。确认服务是唯一工单写入口。

| 目录或模块 | 负责 | 边界 |
| --- | --- | --- |
| `frontend/src/api, stores, App.vue, components` | 客户端类型、请求、流解析、展示和预览 | 不计算报销、不拼本人身份、不把本地缓存当权威 |
| `backend/app/api, middleware, schemas` | 请求 ID、鉴权、资源归属、限额与 Pydantic 校验 | 校验失败时尚未开流，返回 JSON 错误 |
| `agents` | 本地意图、日期和增量字段抽取。模型建议须经本地验证，Provider 和提示词独立版本化 | 模型没有数据库连接、登录凭据或确认工具 |
| `workflows, skills, services` | 状态转移、纯能力、规则匹配、草稿、工单和事务 | 工具只能接收被授权、已验证的参数 |
| `rag, models` | 切分、可见候选、索引、持久化和引用快照 | 排名不改变计费规则。索引可重建，工单快照不可改 |

除第一行外，缩写路径均以 `backend/app/` 为根。实现入口见[一次改价的代码阅读顺序](decisions.md)。

## 2. Agent、Skill 与 Workflow

**Agent** 解决“这句话想干什么”。**Skill** 解决“给定已验证输入能算出什么”。**Workflow** 决定“在什么状态下可以做哪件事”。例如“酒店改为每晚 480 元”只应产生房价修正。Workflow 从会话取原来的城市、晚数与往返合计，废弃旧确认资格，再调用计算和材料 Skill。Agent 即使建议直接建单也不会获得执行权。

```mermaid
flowchart TD
  Start["认证、请求去重、读取本人会话"] --> Route{"识别意图与增量"}
  Route -->|policy_qa| Search["按身份和日期检索"]
  Search --> Evidence{"可见且充分"}
  Evidence -->|是| Cite["核对本轮证据后作答"]
  Evidence -->|否| Gap["缺依据或冲突"]
  Route -->|expense_review| Merge["合并字段并失效旧结论"]
  Route -->|trip_application| Trip["核对行程和预算"]
  Merge --> Calc["计算已知部分、检查制度与材料"]
  Calc --> Draft["保存草稿与完整缺项"]
  Trip --> Draft
  Draft --> Gate{"允许确认"}
  Gate -->|否| Ask["追问或指明需人工处理"]
  Gate -->|是| Preview["提示预览，等待独立操作"]
  Route -->|ticket_lookup| Get["只查本人工单"]
  Route -->|out_of_scope| Explain["说明支持范围"]
  Cite --> Finish["提交消息、运行终态和最后事件"]
  Gap --> Finish
  Ask --> Finish
  Preview --> Finish
  Get --> Finish
  Explain --> Finish
```

### 工具契约摘要

下表中 `Money`、`Fields`、`Citation`、`ExpenseSummary` 等公共类型见 [OpenAPI](openapi.yaml)。[工具注册表](../backend/app/skills/registry.py) 声明输入输出，预审由 [review.py](../backend/app/skills/review.py) 组织，合规、材料与报告的内部类型见 [report.py](../backend/app/skills/report.py)，测试见 [test_skills.py](../backend/tests/test_skills.py)。内部上下文由服务注入，模型参数不能包含用户 ID、会话所有人或审批状态。

| 工具 | 前提与输入 | 输出 | 失败与独立测试 |
| --- | --- | --- | --- |
| `search_policy` | `SearchInput` 和可见的条款集合 | `SearchResult`，含规范化问题、日期、排序、引用和分数 | 无依据、版本冲突、不可见，T01/02/10/18 |
| `extract_expense` | `ExtractionInput` 含本轮消息、任务类型和已知字段 | `Delta` 含变更、待澄清项、错误和计量单位。工作流记录来源消息 ID | 类型错误、字段歧义，T04/07/09 |
| `calculate_expense` | `Fields` 和 `Charges` 含逐晚金额、上限、依据及交通明细 | 整数分计算得到 `Quote`，再组装含公式的 `ExpenseSummary` | 负数、错日期、冲突，T03/06/08/09 |
| `check_compliance` | `ComplianceInput` 含费用摘要和证据错误 | `Compliance` 含证据缺口、超标、人工判断和全零标志 | 未知类别、席别或无规则，T04/10/18 |
| `check_materials` | `MaterialInput` 含制度要求、费用类别、超标状态及已填字段 | `Materials` 分开记录应交、已声明、缺失、未验真 | 声明矛盾、例外不全，T05/22 |
| `generate_report` | `ReportInput` 含金额或预算、证据、合规、材料和路由 | `Review` 含报告、缺项和候选状态，不能写单 | 版本过期、缺必填，T11/17 |
| `get_ticket` | 本人身份和 `TicketQuery`，工单号可选 | 本人 `Ticket[]` 及快照 | 找不到或不归属，T15 |
| `create_ticket` | 仅限独立确认服务。本人、草稿、`Confirmation`、幂等键 | 事务返回 `Ticket` 及是否首次创建的标志 | 越权、旧版、键冲突，T13/15/17/21 |

P0 由固定分支选择工具。P1 在 LangGraph 的每个节点限制候选集合，按阶段只向模型暴露必要定义。[每轮图](../backend/app/workflows/graph.py)执行意图建议、条件抽取、业务和表达。模型在当前允许的步骤发起单个调用，参数仅决定当前任务的结果摘要粒度。服务器绑定已核对的字段、用户和规则。服务失败则沿用同一业务流程，不重放已做的计算。实际使用 Provider 的 `tool_call_id` 配对请求与结果。禁止按模型字符串动态加载函数。查看[实测调用链](../evaluation/results/probes/qwen-tools.json)和[服务异常测试](../backend/tests/test_model.py)。

## 3. 状态与恢复

会话内按 `task_id` 隔离当前任务，`revision` 是会话乐观锁，`draft.version` 是单份草稿版本，`run_id` 是一次执行，`seq` 是一次执行内的事件序号。四者不能互换。会话持久化本人当前任务、意图、确认值、暂估值、来源、更正历史、缺项、不确定字段、证据和工具结果引用、草稿 ID 与版本、待确认动作、最近执行 ID。系统从数据库恢复，不依赖 Python 全局变量。

```mermaid
stateDiagram-v2
  [*] --> Collecting
  Collecting --> Blocked: 保存已知部分
  Collecting --> Ready: 字段与制度齐全
  Blocked --> Collecting: 补充信息或解决冲突
  Ready --> Collecting: 更正或制度变化
  Ready --> Submitted: 本人确认并事务成功
  Ready --> Cancelled: 取消
  Blocked --> Cancelled: 取消
  Collecting --> Cancelled: 新任务替代
  Submitted --> [*]
  Cancelled --> [*]
```

图中 Collecting 是一次执行中的临时步骤。Blocked、Ready 对应 `active` 草稿的不可确认和可确认两种视图。运行终态与工单状态分离。追问结束本次运行，下一条消息创建新运行。已提交任务若需改动，必须另开任务，历史工单不随之变更。

| 事件 | 持久化与恢复动作 |
| --- | --- |
| 新消息与重发 | 先以会话和客户端请求 ID 去重，再比较会话版本。一个会话至多一条运行中记录。不同请求并发时拒绝第二条，防止晚到的回答覆盖新值 |
| 更正 | 接受修改后使旧确认资格失效。完整有效字段、失效标记、依赖结果和新草稿版本在一次短事务中同步。识别到更正但值不清楚时冻结旧版并追问 |
| 断流与停止 | 断开网络不等于取消。通过已存事件序号续读或重新获取会话。显式停止调用取消接口，运行标为 `cancelled`，不自动取消草稿 |
| 进程重启 | P0 单进程启动时将遗留 `running` 置为 `interrupted`，补唯一结束事件。读取上一份完整快照，未完成的更正须重确认。已成功的确认重试只读原单 |
| 并发修改与确认 | 活跃运行期间禁止同会话外部修改、确认。修改和确认在独立短写事务里竞争，按先提交者的版本和生命周期判断后者，见[数据库](database.md) |
| 证据不足或冲突 | 保留可判断部分和可见来源，分别结束为 `no_evidence`、`conflict`。缺用户输入才用 `needs_info`，非二等座为 `manual_review` |

## 4. 确认时序

```mermaid
sequenceDiagram
  actor U as 员工
  participant UI as 草稿预览
  participant API as 确认服务
  participant DB as SQLite
  U->>UI: 资料齐全后点击预览草稿
  UI->>API: GET 最新草稿
  API-->>UI: 版本、摘要、资格、可用时返回 preview_ref
  U->>UI: 明确点击确认
  UI->>API: POST confirm + 版本 + preview_ref + 幂等键
  API->>DB: 开始写事务，检查本人归属和键记录
  alt 同键同请求已成功
    DB-->>API: 取已绑定工单
  else 键冲突、旧版本、不可确认
    API->>DB: 回滚
    API-->>UI: 409 与处理建议
  else 合法请求
    API->>DB: 首次插入或取同版原单，绑定键并提交
    DB-->>API: 唯一工单
  end
  opt 成功或重放
    API-->>UI: 201 新建或 200 原单
    UI-->>U: 工单号、摘要与待审状态
  end
```

## 5. RAG 与模型边界

1. P0 导入受控 JSON 和带元数据的 Markdown，校验时间、范围、内容哈希与冲突。按条款和标题切分，保留表头、城市和单位。长段默认 500 字，重叠 70 字，表格按行保留标题。P1 接受有文本层的 PDF、DOCX，空文件、扫描件和解析失败单独提示。
2. 先按权限、启用状态、业务日和地域筛选。P0 保留数字、城市和制度词，使用中文字符 n-gram 与 BM25。精确计费独立查规则表。P1 通过相同准入集合约束 Chroma，无法保证预过滤时关闭该路，防止候选泄露。
3. [融合排序](../backend/app/rag/ranking.py)默认两路各取 10，按含版本的条款 ID 各自去重，先融合排名再按需重排。保留前 3–5 个证据，显示分数来源。跨期分日查，不能因同为第十二条而去掉一个版本。
4. 最终输出只可引用本轮可见证据，验证来源、版本、有效期和金额，失败则退回受限模板或说明缺口。先校验再发送可见结论，未核对的模型文本不直接流给用户。停用立即排除新查询，历史工单仍读原快照。
5. P1 分开维护意图、字段、选工具、依据问答和表达五份 Prompt，每份记录版本、变量、输出 Schema 和一个失败例。记录模型、Embedding、重排和实际降级状态。模型拒绝、超时或 JSON 非法时只允许一次受控修复或回到本地能力，不自动换外部服务。

## 6. 运行约束与可观测性

单次运行默认 30 秒，可配置至 120 秒。工具最多 8 次，单次业务工具限 8 秒，模型单次默认 8 秒、上限 60 秒，并预留 0.5 秒收尾时间，相同工具、参数和状态无变化时阻断重复。重试也占预算。单条消息最多 4,000 字，普通 JSON 请求体上限 64 KiB，模型消息序列化长度超过 14,000 字符时降级，单次响应最多 128 KiB。P1 单文件初始上限 10 MiB、PDF 100 页，DOCX 限解压体积和文本长度，校验类型、路径、生成存储 ID。

本地服务监听回环地址，容器仅向宿主回环地址映射端口并校验专用网桥，CORS 明确列出开发源。参考 Markdown 分块后以纯文本呈现，不执行原始 HTML 和链接中的指令。按请求 ID、运行 ID、步骤、工具名、脱敏摘要、耗时和状态关联问题。避免在日志里记录完整对话、访问令牌和模型内部推理。持久化的消息、事件和快照只对本人开放，运行库不进 Git。

### 配置边界

配置见[模板](../.env.example)和[实际读取逻辑](../backend/app/core.py)。默认不加载增强功能。[实测参数](models.md)按应用工具链和问答实验分开列出。

| 环境变量 | 当前约定 |
| --- | --- |
| `APP_MODE` | 默认 demo。llm 需要明确的服务地址和模型名，远端要求 HTTPS 与凭据 |
| `ENABLE_LOCAL_DEMO_AUTH` | 默认关闭。本地启动示例显式开启并校验回环地址，不能在公开环境启用 |
| `DATABASE_URL` | 默认本地 SQLite 文件，分库自动追加后缀。也可配置专用本机 PG 数据库，测试使用隔离库 |
| `BRANCH_DATABASE_URL`、`COPILOT_REDIS_URL` | PG 模式需要第二个独立库和账号。报告缓存按需选择，默认关闭 |
| `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` | 默认空。由 Provider 单独检查必要项，不打印密钥 |
| `EMBEDDING_BACKEND`、`RERANK_ENABLED` | 默认 none、false。向量模型与重排模型各自校验，不随聊天配置自动启用 |
| `REQUEST_TIMEOUT_SECONDS` | 默认 30，限制整个执行预算。单次调用还受剩余预算约束 |

## 7. P2 复核和投递

```mermaid
sequenceDiagram
  actor U as 本人员工
  participant W as 工作台
  participant F as 复核服务
  participant DB as 已鉴权的企业库
  participant R as 限定角色
  participant D as 投递服务
  participant S as 本机收件端
  U->>W: 选已确认工单与流程版本
  W->>F: 请求单流程或协作
  F->>DB: 核对所有者和版本，读取快照
  F->>R: 只读字段和允许的检查项
  R-->>F: 结构化检查结果及调用统计
  F->>DB: 锁内重读版本与快照，按序保存报告
  F-->>W: 返回结论或版本冲突
  W->>D: 查看沙箱预览
  D->>DB: 校验最新报告并重算标准资格
  D-->>W: 返回投递引用或不可投递原因
  U->>W: 另行确认模拟投递
  W->>D: 提交复核号、引用、本人意愿和幂等键
  D->>DB: 重新验证，原子写授权、待发事件和审计
  loop 每个已授权且未完成的有序事件
    D->>S: 事件编号、投递编号、动作及必要金额
    S->>DB: 按事件号去重，提交回执及必要的站内信
    S-->>D: 返回回执，或应答丢失
    D->>DB: 记录完成或待重试，失败即暂停
  end
  D-->>W: 返回实际状态和审计
```

[复核入口](../backend/app/api/collaboration.py)将并发运行限制为每进程 4 次。各角色共用一次复核的时间预算。MCP 会话校验、可选模型和工具执行都在读取事务结束后进行。锁内只做校验、确定性复算和数据写入。失败报告可追溯，版本已变则拒绝发布。可视化编辑只允许有限角色、顺序和并行方式。

[沙箱入口](../backend/app/api/sandbox.py)只在新授权或显式重试时推进事件，按财务、通知的顺序处理。撤回追加同样两条事件。财务回执与站内通知有独立状态，财务已经收件时仍可能存在一条待重试的提醒。收到重复确认只读当前状态。各通道使用不同的进程内凭证，收件服务不对外监听。

[变更提醒](../backend/app/services/mailbox.py)在每个企业库内按员工注册，单人最多四个、每次最长四秒，使用新连接重新鉴权。短时 SSE 发送当前变化标识，客户端有变化再读取收件箱。跨线程用 `loop.call_soon_threadsafe` 唤醒异步监听者。进程重启后的首帧会触发同步，持久化事实由 SQL 提供。[业务动作与恢复步骤](p2.md)列出故障时的实际结果。
