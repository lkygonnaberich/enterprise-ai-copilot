# 数据库设计 · SQLite 与可选 PostgreSQL

[可执行 DDL](schema.sql) 用于空内存库验证，**不用于升级现有库**。表、外键、检查与索引在 SQL 中定义，下面解释读写顺序及数据库能保证的边界。P0 已使用 [SQLAlchemy Core](../backend/app/models/database.py) 与 [Alembic 初始迁移](../backend/migrations/versions/0001_local_workflow.py) 建立 15 张业务表和 Alembic 版本表。[第二次迁移](../backend/migrations/versions/0002_knowledge.py)追加资料元数据、索引构建和评测摘要，P1 共 18 张业务表。P2 新增 9 张，当前为 27 张业务表和独立的版本表。两家企业采用相同表结构，各有自己的数据库。

## 1. 实体与所有权

```mermaid
erDiagram
  USERS ||--o{ SESSIONS : owns
  SESSIONS ||--o{ RUNS : executes
  RUNS ||--o{ MESSAGES : records
  RUNS ||--o{ RUN_EVENTS : streams
  RUNS ||--o{ TOOL_CALLS : audits
  RUNS ||--o| FEEDBACK : receives
  RUNS ||--o{ CITATIONS : cites
  DOCUMENTS ||--o| UPLOADS : metadata
  DOCUMENTS ||--o{ CLAUSES : contains
  CLAUSES ||--|{ CHUNKS : segments
  CHUNKS ||--o{ CITATIONS : anchors
  DOCUMENTS ||--o{ INDEX_BUILDS : indexes
  SESSIONS ||--o{ DRAFTS : prepares
  DRAFTS ||--|{ DRAFT_VERSIONS : revises
  DRAFT_VERSIONS ||--o| TICKETS : confirms
  TICKETS ||--|{ CONFIRMATION_KEYS : binds
```

图为成功入库后的业务关系。失败文档可暂时没有条款。评测结果 `evaluations` 独立按数据集版本组织，不直接关联个人消息。

| 表与键 | 存储内容与约束 | 关键查询 |
| --- | --- | --- |
| `users.id`、`sessions.id` | 角色、启用标志。会话 FK 为 owner_id，revision 递增，state_json 保存当前任务快照 | 按本人和更新时间倒序 |
| `runs.id`、`messages.id` | 运行归属会话，唯一 (session_id, client_request_id)。同会话仅一条 running。每轮最多一条用户消息和一条归并后的助手消息 | 会话历史按开始时间、ID 排序 |
| `run_events(run_id,seq)`、`tool_calls(run_id,step)` | 按顺序存可回放事件和脱敏工具摘要。每次运行最多一个 done | 恢复 seq 之后的事件，按 step 查耗时与结果 |
| `documents.id` | 每行代表一个版本，业务标识 (document_id,version) 唯一。哈希去重，trust 与 visibility 独立 | 先过滤 active、visibility、trust |
| `clauses.clause_id`、`chunks.chunk_id` | 分别关联文档版本和条款。同条款内 ordinal 唯一。结构化规则保存在 rule_json，检索正文保存在 body | 按类别、适用范围、闭区间筛选，再按结构化城市键查值 |
| `citations(run_id,chunk_id,as_of)` | 记录当轮证据、适用日、版本、片段及排名。多晚同一条款可以按日区分 | 按运行恢复或反查分块影响 |
| `drafts.id`、`draft_versions(draft_id,version)` | 同一会话一个活动草稿，同任务一份草稿。版本只追加，最新版本取主键倒序第一行。preview_ref 全局唯一 | 按本人、会话、任务查找，连同最新版本和 needs_recheck 决定资格 |
| `tickets.id` | 对外编号即主键。复合外键核对草稿归属和确切版本，(draft_id,draft_version) 唯一 | 按本人和创建时间倒序。只读 snapshot_json 还原历史 |
| `confirmation_keys(owner_id,idempotency_key)` | 同一用户的确认键只绑定一个请求摘要和本人工单。多键可指向同一工单 | 同键重试按主键查原结果 |
| `feedback.run_id` | 本人一次运行一条可更新反馈。来源由服务区分 demo、test、user | 通过运行与会话回查授权、证据及工具摘要 |
| `uploads.document_row_id` | 上传版本的业务有效期和 `replaces_id` | 旧版引用在新版本解析和建索引完成后切换。失败时旧文档保持可用 |
| `index_builds(document_row_id,backend,index_version)` | P1 存模型、维度、错误和版本。同文档同后端只有一份 ready | 单版本重建失败会标记 failed 并降级 BM25。新资料发布失败时旧资料继续可查 |
| `evaluations.id` | 启动时读取通过结构校验的同名报告，按 ID 去重。保存数据集版本、变体、样本数和报告摘要，未运行带原因 | 按版本与时间比较，原始评测文件另存 |

### 字段口径

- ID 使用服务端生成的不透明字符串。文档 API 路径参数是 `documents.id`，对外名为 `document_row_id`。引用另带制度逻辑编号 `document_id`（例如 TRAVEL）和版本。工单 ID 在 API 名为 `ticket_id`。
- 日期用 ISO 自然日，时间戳统一 UTC 固定格式并带 Z，展示转上海时区。金额列为整数分。四项小计要么全部空，要么全部非负且满足恒等式。部分项未知时汇总只覆盖已知金额，范围与缺项进入 report_json。
- state_json 保存 task_id、intent、confirmed_fields、estimated_fields、missing、uncertain、changes、citation_refs、tool_refs、draft_id、draft_version、pending_action、last_run_id。fields_json 为当版输入，report_json 包含逐晚明细、材料和证据，policy_hash 绑定实际采用的条款集合与内容。JSON 形状由 [Pydantic 模型](../backend/app/schemas/contracts.py) 校验，SQLite 约束检查 JSON 合法性。当前结构由 Alembic 迁移版本管理，JSON 本身不另设版本号。
- 制度咨询可在 `runs.summary_json` 增加 `policy_query` 和 `policy_revision`。前者仅包含限定主题、城市、给定的适用日和是否待补日期。后者是本轮提交后的会话版本。二者不进入对外运行详情。服务端只读取当前企业库内本人会话的 `last_run_id`，要求所属会话与版本均一致，且上轮为成功或待补的制度查询。刷新和重启不改版本。表单编辑、另开任务或新一轮无关输入均不能复用该条件。旧记录没有这些字段时无须回填，首次追问建议重述完整问题。
- 版本和工单快照按业务约定只追加。工单保留来源草稿与版本。快照含类型、本人确认时间、用途、费用与公式或预算、材料声明、未核实项、条款原文和哈希。禁止级联删除历史。停用只影响后续准入，原工单无需依赖当前索引。
- 本地演示登录签发短期随机令牌，单进程可使用易失令牌存储。过期或重启后以同一演示身份重新登录即可读取原状态。不把令牌当作会话或业务数据，不记录明文密钥。

### 内容哈希的粒度

| 位置 | 计算对象 | 用途 |
| --- | --- | --- |
| documents.content_hash | 模拟 JSON 中按逻辑文档版本取记录。本批每条独立成文，采用条款记录的规范化哈希。普通上传取文件字节哈希 | 重复导入识别。不能把整份 policies.json 的同一文件哈希赋给全部 6 行 |
| chunks.content_hash | 实际检索正文的 UTF-8 内容，包含单位和必要表头 | 与 chunk_id、索引版本一起判断是否需要重新编码 |
| Citation.content_hash | 引用的源文档版本哈希，配合 clause_id、chunk_id 和原文快照 | 追溯采用的源版本，不依赖当前排序 |
| draft_versions.policy_hash | 业务类别、城市，以及按条款 ID、源哈希和适用日排序的引用集合。身份用于计算前筛选可见记录 | 相同事实得到相同政策指纹。文档停用、适用范围或内容变化需重新预览，单纯调换检索顺序无需换版 |

## 2. 写入协议

**消息**　先检查本人会话。相同客户端 ID 与相同规范化请求体只续读，变更内容返回 409。首次创建运行和用户消息在同一事务中。提交后才推送事件。计算或模型调用期间不持有写锁。接纳新请求时检查 revision，工具事件独立持久化。最终将新状态、草稿版本、助手消息、终态及 done 放入同一短事务。唯一索引保证至多一个 done，服务负责补齐缺失的 done 并禁止其后追加事件。

**修改**　检查无在途运行、归属、活动状态和期望版本。读取最新版本后校验 patch，重新计算并追加 version+1。冻结旧确认引用，即便改回原数值也生成新版本。版本冲突返回 409。修改与确认共用写锁，提交后不能再追加新版本。

**确认**　SQLite 用同一连接开启 `BEGIN IMMEDIATE`，先判本人，再按以下顺序执行。数据库只解决互斥、引用和唯一性，业务条件由确认服务核对。

1. 请求摘要覆盖操作名、路径中的草稿 ID、版本、preview_ref 与 confirmed。先查 (owner_id,key)，同摘要直接返回原单，不因已经提交而拒绝合法重试。异摘要返回 `IDEMPOTENCY_CONFLICT`。
2. 新键检查草稿是否为本人最新版本，校验预览引用。若同版已提交且请求匹配，则将新键绑定原单，并返回 200。原单快照不随当前制度重算。
3. 首次确认需无运行中修改、未冻结、未取消、route 可提交。重新匹配当时费用日及当前流程所需的有效条款，比较 policy_hash、材料和路由。变化则拒绝旧预览，回滚后要求重新计算。
4. 一次事务内写工单及快照、绑定键、将草稿改为 submitted、更新会话待办与 revision，提交后才返回 201。任一步失败全部回滚。`BEGIN IMMEDIATE` 让并发请求依次检查幂等键与草稿状态。唯一约束作为最后一道保护，写入异常回滚整笔操作。锁超时返回可重试错误，客户端保持同一键。

## 3. 初始化、升级与验证

1. 对每个连接在事务开始前执行 `PRAGMA foreign_keys=ON`，设置有限 busy_timeout。P0 使用本地文件和单进程，已启用 WAL，连接忙等待上限为 5 秒。SQLite 同时只有一个写事务，模型推理和网络等待必须在写事务外。[SQLite 事务说明](https://www.sqlite.org/lang_transaction.html)与[SQLAlchemy 外键配置](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#foreign-key-support)
2. 空库由 Alembic 迁至 head，按 alias 和文档版本幂等装载普通员工、仅本地管理员和 6 条模拟资料。第二名员工及冲突制度仅属于测试夹具。相同内容重复导入返回已有记录，不自动激活已停用文档。同版本不同内容拒绝覆盖。只允许可信初始化过程写入 policy。
3. 升级前停止进程，备份数据库、同名 .assets 目录和 WAL 等伴随文件，使用批量迁移处理 SQLite 改表约束，验证版本、条数、外键和历史快照。失败回滚或恢复备份，在副本上复测。禁止通过清库替代升级。索引版本变化独立重建。
4. 当前可执行 `py -3.11 -B -m unittest discover -s tests -p test_schema.py -v`。它用内存库验证 DDL 和反例。另见[空库、重复初始化与迁移往返](../backend/tests/test_foundation.py)、[含旧消息的 P0 升级](../backend/tests/test_upgrade.py)、[双连接确认与写入回滚](../backend/tests/test_tickets.py)、[进程重启](../frontend/e2e/recovery.spec.ts)及[隔离](../backend/tests/test_boundaries.py)。未做物理断电实验。

## 4. P2 新增的九张表

| 表 | 约束和用途 |
| --- | --- |
| `tenant_identity` | 只允许一行，数据库一旦绑定企业，配置指向另一企业就拒绝。含历史用户的未归属库只能归入 demo |
| `review_flows` | 每个所有者和版本一行。内置 v0 首次写入时固化，保存或恢复只追加版本 |
| `review_runs` | 用外键绑定本人、工单和流程版本。按同一工单内的 sequence 排序，记录快照摘要、预览引用、检查与耗时。接口返回最近 20 次 |
| `deliveries` | 一个工单只能投递一次。三列外键要求报告、工单和所有者同时匹配。金额为正整数分 |
| `delivery_keys` | 本人和键联合唯一。摘要覆盖操作、工单、确认体，提交和撤回需不同键 |
| `delivery_events` | 同一投递序号 1–4 唯一，依次为财务收件、通知、财务撤回、撤回通知。回执非空与 received 等价 |
| `sandbox_receipts` | 本机接收端每个事件只有一份回执，另核对负载摘要。接收成功与发送方收到响应是两个事务 |
| `delivery_audit` | 投递号加序号作为主键。排队、失败和完成均由服务追加，事件和投递必须匹配。演示库没有防篡改存储 |
| `inbox_messages` | 按事件号唯一，投递和所有者共同约束归属。记录本人已读时间，重复标记保留首次时间 |

[第三次迁移](../backend/migrations/versions/0003_review.py)增加复核与企业归属，[第四次迁移](../backend/migrations/versions/0004_sandbox.py)增加投递和通知。数据库保证外键和唯一性。当前流程是否匹配、证据是否有效、前序回执是否已登记，由[复核](../backend/app/services/reviews.py)、[授权](../backend/app/services/delivery.py)和[收件端](../backend/app/providers/sandbox.py)分别核验。

### 同一事务协议对应两种数据库

- SQLite 每个企业单独的库文件、附件和向量目录。主库沿用原路径，第二家首次登录时初始化。写事务使用 `BEGIN IMMEDIATE`。
- PostgreSQL 在启动时分别连接两个本机数据库。PG 需 16 及以上，实测 17.12。[迁移适配](../backend/migrations/ddl.py)仅转换仓库内的固定 DDL，将分值列改为 BIGINT，以 `IS JSON` 检查 JSON 文本。快照读使用 REPEATABLE READ 和 READ ONLY。短写事务使用 `pg_advisory_xact_lock` 在当前数据库内排队，提交或回滚均释放。并发读、跨库写仍可并行。同库写吞吐受到串行化限制。
- 关系数据是事实来源。Redis 只保留五分钟的评测摘要。Chroma 是可重建的派生索引。搬迁按企业顺序在空目标复制，核对原件和关系数据，排除 Chroma 状态。两端备份、版本限制与[可执行的往返命令](environment.md)需一起阅读。
