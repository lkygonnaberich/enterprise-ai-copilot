# API 契约 · v1

[OpenAPI 3.1 文件](openapi.yaml)定义 36 个操作，其中 P0 19 个、P1 新增 6 个、P2 新增 11 个。[服务入口](../backend/app/main.py) 的 `GET /openapi.json` 发布全部操作。`x-stage` 标记首次交付阶段。[联调测试](../backend/tests/test_contract.py) 对照原生 FastAPI 路径、方法和操作标识，逐个调用已开放接口并校验 JSON 与 SSE 响应。[前端类型](../frontend/src/api/schema.d.ts) 从同一份完整规范生成。

## 1. 通用约定

- 所有路径带 `/api/v1`。JSON 和事件均为 UTF-8。时间戳带时区，日期为上海自然日。外部金额固定两位、单位为含税人民币元，单笔最多 8 位整数，汇总最多 12 位整数。未知项允许 null，不能用隐含 0 代替。金额、版本上限属于输入保护，不是制度标准。
- 仅 `GET /health` 与本地 `POST /demo/login` 可匿名。显式开启本地演示后，服务把 employee 或 knowledge_admin 映射至固定本地用户，返回短期 Bearer 令牌。其余请求带 `Authorization: Bearer <token>`。只能在回环地址使用，配置关闭时登录路由返回 404。角色切换是演示能力，不能用作生产认证。测试员工 B 由隔离测试创建并签发测试令牌。
- 资源按认证主体过滤。越权访问私有 ID 与不存在统一 404，管理操作权限不足为 403。知识管理员没有跨用户读取会话或工单的特权。模型、消息和表单不能设置用户、最终金额、审批状态或工具权限。
- 每次请求生成 `X-Request-ID`，对应错误体 request_id。分页使用不透明 cursor、limit（默认 20，最大 100），返回 items 和 next_cursor，结束为 null。会话详情用 messages 字段承载消息页，先取最新页，页内按时间正序。分页游标绑定本人及过滤条件。

## 2. 能力清单

P2 新增操作列于第 10 节。表中省略统一前缀。`{id}` 按所在资源解释。文档路径使用版本行 ID，不使用 TRAVEL 之类的逻辑编号。

| 路径与方法 | 请求 → 成功响应 | 权限及阶段 |
| --- | --- | --- |
| GET /health | 200 Health，含服务、数据库、索引、实际模式与降级信息 | 匿名看主库，有凭证看当前企业 P0 / P2 |
| POST /demo/login | Login → 200 LoginResult | 本地 P0 |
| POST /sessions、GET /sessions | NewSession → 201 SessionHeader，列表 200 SessionPage | 本人 P0 |
| GET /sessions/{id} | 200 SessionDetail，含 state、消息、引用和 revision | 本人 P0 |
| POST /sessions/{id}/messages | MessageInput → 200 text/event-stream | 本人 P0 |
| GET /documents、GET /documents/{id}/chunks | 200 DocumentPage / ChunkPage，可传 chunk_id 精确定位 | 可见范围 P0 |
| POST /knowledge/search | SearchInput → 200 SearchResult，含实际模式、排序、证据、缺口 | 可见范围 P0，向量及重排 P1 |
| POST /documents | multipart Upload → 201 Document，重复内容 200 | 管理员 P1 |
| POST /documents/{id}/reindex、POST /documents/{id}/deactivate | 重建 202、停用 200，均为 Document | 管理员 P1 |
| GET /drafts、GET /drafts/{id} | 200 DraftPage / DraftPreview，只有详情可取确认引用 | 本人 P0 |
| PATCH /drafts/{id}、POST /drafts/{id}/cancel | DraftEdit / VersionInput → 200 Draft | 本人 P0 |
| POST /drafts/{id}/confirm | Confirmation 与幂等键 → 201 / 200 Ticket | 本人 P0 |
| GET /tickets、GET /tickets/{id} | 200 TicketPage / Ticket，带模拟标识及历史快照 | 本人 P0 |
| POST /feedback | FeedbackInput → 200 Feedback，来源由服务标注 | 本人 P0 |
| GET /runs/{id}、POST /runs/{id}/cancel | 200 Run，包含实用摘要及最新 seq | 本人 P0 |
| GET /runs、GET /skills、GET /evaluations | 200 RunPage / SkillList / EvaluationPage | 本人轨迹、授权的只读目录与脱敏结果 P1 |

知识检索支持 `query`、`category`、`city`、`as_of`、`mode` 与 `limit`。未填筛选条件时省略字段。文本日期无效、同一查询包含多个日期或并列目的地，或显式城市、日期与文本不一致，服务返回 422 并标明字段。超出制度范围的有效查询返回 `no_evidence`。

例如 `{"query":"去上海出差，住宿标准和高铁席别的规定分别是什么？"}` 只检索住宿和高铁，不混入报销材料。显式传入 `"category":"rail"` 时只查高铁，`limit` 仍限制最终返回条数。知识页按实际命中展示，聊天要为每个主题找到对应依据才会给出完整结论。若只问住宿发票需要哪些材料，按材料问题处理，无需指定城市。

P1 的新版本参考资料通过 `replaces_id` 指定替代对象，成功解析和建立索引后才切换。旧版停用不删历史快照。普通上传不可设置 trust 或新增计费规则。管理员的检索调试和普通问答均执行可见性过滤。

## 3. 会话、更正与事件流

聊天与知识库使用相同的主题识别。例如 `POST /knowledge/search` 提交 `{"query":"超出住宿标准要怎么处理？"}`，在默认模拟制度下返回 FLOW。该问题只问超标去向，无须提供城市。显式指定类别时只搜索该类别，无匹配时不扩展到其他类别。

制度咨询可单独补城市或日期。示例为同一会话依次发送 `2026年9月30日住宿标准和高铁席别怎么规定？`、`深圳`、`2026年10月1日呢？`。首轮追问城市。第二轮返回 450 元和二等座依据，第三轮返回 500 元和二等座依据。每一轮按当前身份和有效制度重新检索，分别使用新的请求编号和最新会话版本。该行为不需要客户端传入历史问题、条款或金额。另开任务、插入其他业务操作后应完整提问。已有草稿时，单独补充查询城市不会成为变更目的地的指令。

新会话 revision 为 0。每条新消息带最近一次读取的 revision。每个客户端请求生成一个唯一 client_request_id。首次运行按版本接纳，同请求重放先查历史绑定，不能用变化后的 revision 覆盖重放内容。相同 ID 携带不同内容返回 409。明确新任务传 `start_new_task=true`，清空前一任务业务上下文，不删除历史记录。

产生草稿的助手回复可带 `draft_origin`，例如 `{"draft_id":"draft_demo","version":1}`。它来自本轮已保存的 `draft_ready` 事件，不含预览引用。用户消息、纯问答和缺少该事件的历史记录省略该字段。若表单已保存到 v2，v1 回复的原文和金额仍不变。当前金额与确认资格以草稿详情为准。

**MessageInput**

```json
{"client_request_id":"msg_change_001","expected_revision":1,"text":"酒店其实是每晚 480 元。"}
```

下方摘录改价场景的**协议片段**。为了便于阅读，省略了 1–6 和 8–17 的工具及引用等事件。真实流必须连续，编号和耗时只作示例。事件名映射到 OpenAPI 中 `x-event-schemas` 下的 data 模型。

```text
id: 7
event: tool_finished
data: {"run_id":"run_02","seq":7,"tool":"calculate_expense","step":3,"duration_ms":2,"status":"ok","result":{"known_cny":"1820.00","within_cny":"960.00","excess_cny":"0.00","pending_cny":"860.00","detail":"超标 0.00 元"}}

id: 18
event: answer_delta
data: {"run_id":"run_02","seq":18,"text":"已知支出 1820.00 元，预计标准内 960.00 元。若高铁为二等座且票据有效，预计标准内合计 1820.00 元。未提供的费用日期按 2026-12-27 制度暂估。高铁是什么席别？"}

id: 19
event: needs_input
data: {"run_id":"run_02","seq":19,"missing":["train_seat","receipt_status","start_date","end_date","purpose","expense_scope","check_in","check_out","rail_dates"],"question":"高铁是什么席别？"}

id: 20
event: draft_ready
data: {"run_id":"run_02","seq":20,"draft_id":"draft_A","version":2,"can_confirm":false,"route":"blocked"}

id: 21
event: done
data: {"run_id":"run_02","seq":21,"status":"needs_info","revision":2,"actual_mode":"demo","missing":["train_seat","receipt_status","start_date","end_date","purpose","expense_scope","check_in","check_out","rail_dates"]}

```

- 客户端用 `fetch` POST，先判 HTTP 状态和 Content-Type。开流前失败走 JSON。开流后按真实过程发 run_started、tool_started、tool_finished、citation、answer_delta、needs_input、draft_ready。只发发生过的事件。error 用于说明错误，唯一终止事件为 done，失败时 `done.status=failed`。draft_ready 表示有可读草稿，能否确认看 can_confirm。
- 使用增量 UTF-8 解码，跨字节和网络块保留余量。兼容 CRLF、LF 与 CR，按空行派发，合并多行 data，忽略注释行。最后一帧未结束不能判成功。按 (run_id,seq) 去重，序号从 1 递增，id 对应 seq。[SSE 事件格式](https://html.spec.whatwg.org/multipage/server-sent-events.html#parsing-an-event-stream)
- [客户端](../frontend/src/api/client.ts) 遇到断流自动续读一次，使用原请求体和 `Last-Event-ID` 头传最后完整处理的序号。服务端只回放后续事件，仍在运行则接续等待。没有游标从头回放，超过已知最大序号返回 409。完整处理 done 后读取最新会话与草稿。若重连仍失败，客户端尝试读取会话和运行快照，保留手动重试入口。
- 主动停止用 `POST /runs/{id}/cancel`，返回实际终态，重复停止不会重复写入。网络断开本身不能证明后端停止。进程中断恢复为 interrupted 后，用新请求 ID 显式重试，先确认最新 revision。

## 4. 草稿与工单

PATCH 只接收可编辑字段。省略字段保留，显式 null 清空。前后矛盾需澄清，禁止把多种房价格式相加。若从逐晚列表切换到统一房价，需同时清除旧列表。版本相同才可修改。即使改回旧金额也递增版本。制度变化可发 `{"version":2,"recalculate":true}` 形成新修订。修改或取消后重新读取会话 revision。

**DraftEdit**

```json
{"version":1,"patch":{"hotel_rate_cny":"480.00"}}
```

若必填未齐，预览的 preview_ref 为 null。草稿的 missing 只列阻断确认的字段。材料清单中的 materials.missing 还会列出可在例外复核中补充的材料。二者不能互相代替。

列表和详情在读取时检查确认资格。上次运行中断、上海申请日跨日、适用制度或计算结果有变化时，`needs_recheck=true`，可选的 `recheck_reason` 分别为 `interrupted`、`application_day_changed`、`policy_changed`。此时保留旧结果，`can_confirm=false`，详情不返回有效预览引用。例如，昨天预览过的第 4 版今天读回时，响应的相关字段如下。

```json
{
  "draft": {
    "version": 4,
    "can_confirm": false,
    "needs_recheck": true,
    "recheck_reason": "application_day_changed"
  },
  "preview_ref": null
}
```

读取不会自动写新版本。本人点击重新计算后发 `PATCH`，重新预览新版本。已经打开的旧页面仍要经过确认事务的独立校验，过期引用不能建单。已提交工单重放返回提交时的原快照。

下面是仅改房价、尚未补席别时的费用摘要。stay_date 为 null 表示实际入住日期待补，as_of 表示暂估时采用的制度日期。

**ExpenseSummary**

```json
{
  "known_cny": "1820.00",
  "within_cny": "960.00",
  "excess_cny": "0.00",
  "pending_cny": "860.00",
  "conditional_cny": "1820.00",
  "condition": "高铁为二等座且票据有效",
  "estimated": true,
  "unknown_items": [],
  "nights": [
    {"night_index":1,"stay_date":null,"as_of":"2026-12-27","paid_cny":"480.00","cap_cny":"500.00","within_cny":"480.00","excess_cny":"0.00","clause_id":"TRAVEL-v2.1-12","formula":"min(480.00, 500.00)"},
    {"night_index":2,"stay_date":null,"as_of":"2026-12-27","paid_cny":"480.00","cap_cny":"500.00","within_cny":"480.00","excess_cny":"0.00","clause_id":"TRAVEL-v2.1-12","formula":"min(480.00, 500.00)"}
  ],
  "rail_cny": "860.00",
  "rail_status": "pending"
}
```

补齐后重新 GET 预览。本例假设草稿已到第 3 版。只能在用户点击确认后发送如下请求，示例头为 `Idempotency-Key: confirm_local_000001`。preview_ref 是服务端随修订生成、仅通过合格预览返回的引用，不能替代身份认证，也不能证明人实际阅读了界面。

**Confirmation**

```json
{"version":3,"preview_ref":"preview_A_3","confirmed":true}
```

| 情形 | 结果 |
| --- | --- |
| 首次合法确认 | 201，返回不可变工单快照，草稿关闭 |
| 同用户同键同内容，或超时后相同请求重试 | 200，原工单编号及快照，不能因已提交而拒绝 |
| 同用户换键确认同一已提交版本且引用相同 | 200，绑定新键并返回原工单 |
| 同键异内容或不同草稿 | 409 IDEMPOTENCY_CONFLICT，不返回其他申请详情 |
| 未提交的旧版、预览引用失效、制度变化 | 409 VERSION_CONFLICT / PREVIEW_STALE / POLICY_CHANGED，重新查看及重算 |
| 未确认、伪造金额或携带用户 ID | 422 VALIDATION_ERROR，无写入 |
| 不完整、冻结、取消或会话忙 | 409 DRAFT_BLOCKED / DRAFT_CLOSED / SESSION_BUSY |

客户端在点击时生成并保留一个键，超时重发同一输入。不要为重试换键，不能自动确认新修订。数据库防重顺序见[写入协议](database.md)。

## 5. 错误模型

**Error**

```json
{"code":"VERSION_CONFLICT","message":"草稿已经更新，请查看最新版本。","request_id":"req_A17","retryable":false,"fields":["version"]}
```

| HTTP | 典型 code | 客户端行动 |
| --- | --- | --- |
| 400 / 422 | BAD_REQUEST / VALIDATION_ERROR | 检查格式、缺字段和范围，修改后重发 |
| 401 / 403 / 404 | UNAUTHENTICATED / FORBIDDEN / NOT_FOUND | 本地重新登录、提示无权限或资源不可用 |
| 409 | 上表冲突、REQUEST_ID_CONFLICT、CURSOR_CONFLICT | 读取最新状态，禁止自动提交变更后的内容 |
| 413 / 415 | PAYLOAD_TOO_LARGE / UNSUPPORTED_MEDIA | 缩小请求或更换允许格式 |
| 500 / 503 / 504 | INTERNAL_ERROR / DB_BUSY / PROVIDER_UNAVAILABLE / TIMEOUT | 以 retryable 为准有限重试。确认不明时只重放同键同载荷 |

业务缺信息或缺证据可正常结束运行，不能伪装成服务器故障。外部 Provider 降级成功时显示实际模式和原因。请求失败的诊断信息不含密钥、堆栈、他人标识或原始模型报文。

## 6. 联调示例（启动本地服务后使用）

以下只登录演示账户、创建会话并发一次咨询，不确认工单。按 [README](../README.md) 用 `--demo` 启动后执行，默认地址为 `127.0.0.1:8000`，换端口时请同步修改示例。

**PowerShell 7**　此示例在流结束后打印内容，产品前端按帧读取。

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$json = 'application/json; charset=utf-8'
$login = Invoke-RestMethod -Method Post -Uri "$base/demo/login" -ContentType $json -Body '{"profile":"employee"}'
$headers = @{Authorization = "Bearer $($login.access_token)"}
$chat = Invoke-RestMethod -Method Post -Uri "$base/sessions" -Headers $headers -ContentType $json -Body '{}'
$body = @{client_request_id = [guid]::NewGuid().ToString(); expected_revision = $chat.revision; text = '深圳住宿上限是多少？'} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$base/sessions/$($chat.session_id)/messages" -Headers $headers -ContentType $json -Body $body
```

**macOS / Linux**　使用 curl 和 Python 3。

```bash
base=http://127.0.0.1:8000/api/v1
token=$(curl -fsS "$base/demo/login" -H 'Content-Type: application/json' -d '{"profile":"employee"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
sid=$(curl -fsS "$base/sessions" -H "Authorization: Bearer $token" -H 'Content-Type: application/json' -d '{}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["session_id"])')
curl -fsSN "$base/sessions/$sid/messages" -H "Authorization: Bearer $token" -H 'Content-Type: application/json' -d '{"client_request_id":"first_query","expected_revision":0,"text":"深圳住宿上限是多少？"}'
```

## 7. P1 模型与诊断

`GET /health` 的 `configured_mode` 表示请求路径，`actual_mode` 表示当前可用配置。外部端点不会因探针被动触发计费调用。单次实际执行以 `done.actual_mode` 和 `GET /runs/{id}` 为准。选择了模型但协议失败时，保留可验证的业务计算，返回 `degraded_reason`。例如模型返回了未知工具，终态可为 `{"status":"needs_info","actual_mode":"demo","degraded_reason":"模型提出未授权工具，已使用本地流程。"}`，片段省略 ID、修订号和缺项。模型记录只包括提示词版本、模型标识、接口返回的用量、工具配对和失败分类。`source=simulated` 表示受控测试。仅当携带对应工具结果的后续模型请求收到了响应时，才标记 `paired=true`。

## 8. 资料管理

管理员可从列表字段 `can_update` 判断当前资料是否可更新。向 `POST /api/v1/documents` 发送 multipart/form-data。示例字段为 `title=会议室使用指南`、`version=v1`、`visibility=employees`、`effective_from=2026-01-01` 和单个 `file`。例如 UTF-8 的 `guide.md` 正文为“提前两天预约会议室”。更新附上 `replaces_id` 和新版本号。允许省略 `effective_to`。重送同内容、同元数据时返回已有行和 200。首次创建返回 201，请继续检查 `status` 和 `last_error`。格式不支持返回 415，超过 10 MiB 返回 413，重复表单字段或错误日期返回 422。重建使用 `POST /documents/{id}/reindex`，返回 202。停用使用 `POST /documents/{id}/deactivate`，返回 200，重复调用不恢复版本。员工无写权限，受信规则不能通过普通上传覆盖。

## 9. 诊断与评测

`GET /runs?limit=20` 按启动时间倒序返回本人的运行，含工具步骤、节点、证据与本人的反馈。`feedback.source=demo` 表示使用模拟身份录入，测试和真实反馈另行区分。`GET /skills` 从当前注册表生成业务输入、输出 Schema 及权限。模型工具额外通过仅接受当前任务的参数适配器，不能填业务对象或指定用户。

`GET /evaluations` 只读取已导入的报告摘要。没有报告时返回 `{"items":[],"next_cursor":null}`。例如未配置回答模型时使用 `"status":"not_run"`、`"metrics":{}` 并附原因。`source` 为 `offline`、`model` 或 `simulated`。`split` 标明开发、测试或完整集合，`tag` 标明实验批次。每个指标在 `denominators` 下使用同名键。报告不能经此接口执行或写入。

## 10. P2 复核与沙箱

沿用 `/api/v1`、本地 Bearer 和统一错误体。登录可指定 `tenant` 为 `demo` 或 `branch`，省略选原库。此后租户从短期凭证查得。请求不接受可变的数据库、命令、网址或收件人。以下 `{id}` 取本次演示中本人创建的模拟工单或通知编号。模拟数据不会发送给企业或个人。

**SaveFlow**

```json
{"expected_version":0,"layout":"parallel","nodes":["policy","materials","itinerary"]}
```

**RunReview**

```json
{"workflow_version":1,"strategy":"team"}
```

**SendSandbox**

```json
{"review_id":"review_example","preview_ref":"preview_example","confirmed":true}
```

| 动作 | 请求与返回 |
| --- | --- |
| GET /review/workflow | FlowHistory。最近 20 版，最新在前，版本 0 是内置方案。database、cache 反映当前企业的存储配置 |
| POST /review/workflow | SaveFlow → 201 Revision。恢复旧方案同样基于最新版本新建，冲突 409 |
| POST /tickets/{id}/reviews | RunReview → 201 ReviewRecord。`single` 是同题单流程基线，`team` 是协作复核。图版本变化拒绝发布。模型或工具故障会记录失败，无法开启投递 |
| GET /tickets/{id}/reviews | ReviewList。按写入序号取最新二十次 |
| GET /tickets/{id}/sandbox | SandboxState。取当前允许的预览或已有投递和事件记录，不写数据 |
| POST /tickets/{id}/sandbox | SendSandbox + Idempotency-Key → 201 Delivery 或 200 已有状态。需本人另行确认，与建单时的确认无关 |
| POST /tickets/{id}/sandbox/withdraw | RecallSandbox，携带 delivery_id、confirmed=true 和新的 Idempotency-Key。返回 200 Delivery |
| POST /tickets/{id}/sandbox/retry | RetrySandbox 携带 delivery_id。仅推动已经确认的未完成事件，返回 200 Delivery |
| GET /inbox/events | 本人可选的短时 SSE。建立连接与通知变化时发送 `inbox_changed`，数据只有 InboxPulse。`seconds` 为 0 到 4，0 仅读取初始事件。每人最多 4 路订阅，超限 429 |
| GET /inbox，POST /inbox/{id}/read | Inbox 分页含全部未读数。以空请求标记为已读，重复返回同一 Notification |

例如，12 月 27 日确认的 1820 元报销，在 28 日复核仍取已提交快照的 FLOW 和 CLAIM 共同记录的 27 日核对流程与材料。系统按各笔费用的实际日期核对金额。预览和首次授权都重新查询当前仍启用的制度。原申请日无法确定、原依据被停用或复算不符时，GET 返回空预览与原因，使用旧引用 POST 返回 409。此规则只用于已提交工单，跨日未提交的草稿需由本人重算。

同一确认键长度 16–128，限定当前企业、用户及操作内容。同键异参 409。写入投递记录成功与收件端已收到分开，以 events 和 status 为准。两种路径都不更改工单的待审状态。

**InboxPulse**

```json
{"revision":"pulse_1234567890abcdef12345678"}
```

订阅只传变化提示，不传令牌、工单号或正文。新消息或已读提交后更新修订标识。收到不同标识才重新 GET 通知。断线后用新连接首帧与上次标识比较，不重放投递或已读操作。进程重启使旧标识失效，已读和未读以数据库为准。
