# 开发进度

**2026-12-29 · D05 公开交付。** 作者确认在 [lkygonnaberich/enterprise-ai-copilot](https://github.com/lkygonnaberich/enterprise-ai-copilot) 公开源码，主分支为 `main`。项目仍在本机运行，未部署公网服务，未指定开源许可证。

- **交付核对**　按已复验的 0.4.0 源码包清单逐项比对 308 个文件，工作区内容与清单一致。`scripts/package_source.py` 核对 764 处相对链接。`git diff --cached --check` 通过。首个提交 `69afabb` 仅按 `.gitattributes` 将初始迁移 SQL 的换行统一为 LF。
- **公开范围**　保留 `.env.example`、虚构制度、演示截图和已审查的评测报告。用 `git check-ignore -v` 与 `git ls-files` 核对，排除本机 `.env`、数据库、上传文件、运行日志和依赖。提交使用 GitHub 隐私邮箱。发布操作未调用真实模型。
- **公开访问复验**　首次推送后，匿名访问仓库首页和演示截图均返回 HTTP 200。用 `git clone` 在空目录获取公开副本，`git rev-parse HEAD` 与远端 `main` 一致。提交 `b32398d` 的 308 个文件与本机的 Git 对象和文件模式逐项相符。`git fsck --full --strict` 通过，`python scripts/package_source.py` 核对 766 处相对链接，`python -B -m unittest discover -s tests` 通过 21 项基础测试。
- **D01 首次远端回归**　[运行记录 52444991257](https://github.com/lkygonnaberich/enterprise-ai-copilot/actions/runs/52444991257) 对提交 `b32398d` 执行 `python scripts/setup.py` 和 `python scripts/verify.py`。Ubuntu 24.04 和 Windows 各自通过 350 项 Python 测试、13 个子测试、20 项前端单测和 76 项浏览器测试。两套环境的结果分开统计，基础测试已包含在 Python 回归中。仅 Ubuntu 执行 `docker compose config --quiet`，未启动容器或接入真实模型。
- **后续复核**　按[交接说明](preflight.md)获取源码，在 [GitHub Actions](https://github.com/lkygonnaberich/enterprise-ai-copilot/actions/workflows/ci.yml) 按提交号查看本次构建结果。以下历史记录中的未建仓、未推送和未执行项均指对应日期。

**2026-12-28 · 已接回 0.4.0 完整版。** 已按作者选择保留 P0、P1 和 P2。项目以本机可复现的求职作品为目标，[计划](development_plan.md)内 A–E 五阶段均已有实现。以下记录区分交出基线、交回包及 Windows 本机复验。对照[上次交接点](handoff-20261227.md)与[交回对比](compatibility.md)查看增量。

## 还剩多少

以本地可演示、可复现的求职项目为范围，**5 个阶段已完成，剩余必做开发模块 0 个**。A 为设计和业务规则，B 为离线问答、费用和确认，C 为模型接入与评测，D 为工程验证和展示，E 为协作复核、企业隔离和本地沙箱。T01–T42 是业务验收场景，和自动化测试数量分开统计。

本机日常启动用 `py -3.11 scripts/start.py --demo`，首次安装及其他系统见[快速开始](../README.md)。[复验说明](compatibility.md)列有兼容性、测试结果及边界。[模型版](deepseek.md)使用独立数据库和端口。组合咨询和接续追问已补题。下一项建议是收集独立拟写的匿名模拟问题，在测试前固定评分规则，评估更多简短问法和拒答理由。现有成绩仅说明固定样例复跑结果。

## DeepSeek 接入 · 2026-12-28

- **C01、C02、C08、E01a 验收计划**　作者选择 DeepSeek。改动前对照交付清单核验 302 个文件，差异为 0。T01、T04、T05、T25 检查制度问答、费用预审和更正。T12、T13、T16、T29 检查密钥隔离、错误降级、单工具权限、重复执行与零工单。T33 检查角色复核。保留 8000 的离线工作台，模型服务使用独立库和 8001 端口。验证启动和健康检查不请求模型，显式连通测试仅发送一条虚构问题。无真实凭据时只记录本机模拟结果。

- **C01、C02 协议验证**　`pytest -q backend/tests/test_deepseek.py` 先得到 11 失败、1 通过。旧实现只发 JSON Schema，未处理专用凭据和 DeepSeek 的工具模式。限定官方地址，把格式要求放进最后一条数据消息，开启 JSON Object 并关闭思考模式，保留本地 Pydantic 校验及角色权限。复跑时加上 `backend/tests/test_model.py`，26/26 通过。HTTP 使用内存模拟，未调用付费端点。下一项为命令行、密钥隔离和单次连接检查。

- **C01、D01 命令行**　启动与密钥检查先有 9 项失败。接入 `scripts/start.py --deepseek` 和 `--check` 后，`pytest -q backend/tests/test_deepseek.py backend/tests/test_model.py backend/tests/test_release.py backend/tests/test_review_roles.py` 得到 58 项通过，Ruff 通过。在 Windows 交互终端用无效测试值验证隐藏输入及独立启动，临时端口 18407 上检查首页、健康状态和登录，0 会话、0 工单、0 通知。原 8000 保持 demo，临时进程已正常关闭。没有向外发送问题。下一步在 T16 浏览器测试中核对调用提示、真实协议的模拟请求和降级详情。

- **C08、B15 浏览器**　桌面首次 1 项通过、1 项失败，模型版输入框仍显示通用演示说明。补上模型服务和计费提示后，运行 `py -3.11 scripts/frontend.py run build` 与 `py -3.11 scripts/frontend.py run test:e2e -- --grep "DeepSeek|deepseek-401"`，桌面、窄屏合计 4/4 通过。界面使用[内存模拟的响应](images/deepseek-simulated.png)，出站审计开启。补充密钥为空、重复 JSON 字段、未授权服务端工具、重定向、格式提示与原始材料隔离测试。

- **D01、D02、C07 首轮回归**　`py -3.11 scripts/verify.py` 通过，Python 309 项和 13 个子测试、Vitest 20 项、Playwright 72 项。只读核对本机既有模型记录，4 轮共 20 次调用均返回成功，10 组模型工具请求与执行对应，未见降级。核对时未发起新请求。这只说明这些调用的协议与执行状态，不衡量回答准确率。

- **E01a 追加检查与修复计划**　`python -m evaluation.review_probe --output runtime/deepseek-audit-20261228/review-control.json` 的 18 个复核结论符合预期，3 条串行记录未通过耗时断言。Windows 上一次约 29.6 毫秒的 HTTP 请求内记录了 32 毫秒。先补 T32 可控时钟回归，再修正 T31–T34 共用的计时与超时判断。T16 检查执行记录，保留原有 1 毫秒舍入容差，检查 3 种模式的结论、工具调用和失败处理。

- **E01a 复测**　`pytest -q backend/tests/test_review_roles.py -k high_resolution` 首次失败，5 项检查共 10 毫秒却记录为 0。角色与整轮复核统一使用 `perf_counter()` 后，结合 `test_collaboration.py`、`test_deepseek.py`、`test_release.py` 复跑 56/56 通过。分别输出 `review-fixed-1.json` 至 `review-fixed-3.json`。单流程、串行、并行每轮各 6/6，共 54/54 通过，270 次只读检查，0 次模型请求，耗时偏差消失。原报告保留。

- **C01、D01 解压预检**　307 个文件重打包字节一致。无密钥、标准输入为 Windows 空设备时，`--deepseek --check` 等待输入，已停止该临时检查。T12、T16、T20 增加空设备回归，要求启动明确退出、无请求、无新库，真实终端仍可隐藏输入。

- **C01、D01 复测**　空设备用例初跑失败。Windows 增加控制台句柄判断后，`pytest -q backend/tests/test_deepseek.py -k "cli or noninteractive"` 4/4 通过。控制台的测试值不回显、不写文件，空设备与关闭的管道均在联网前退出。临时解压目录中用内存模拟 HTTP，预审三次金额正确，上海组合咨询保留深圳草稿，另行明确确认后首次 201、重试 200，重启仅有 1 张工单。加入测试用配置和数据库后再次打包，字节完全一致。复核改动后的整套离线验收 310 项 Python、13 个子测试、20 项 Vitest、72 项 Playwright 通过。该轮启动后才增加空设备回归，最终以再次全量执行的结果为准。

- **B06、B10、C06 追加验收计划**　T01、T02、T10、T16、T18、T29。在不改动原有评测集和历史报告的前提下，用新写的组合咨询检查每一项结论、适用日期、条款和知识库命中。已有草稿时，在离线规则和模拟 DeepSeek 协议下均核对版本、金额和工单数量。先保留首测结果，再处理能复现的问题。

- **B06、B10、C06 组合题首测**　16 题共 35 个子项。空白会话、已有离线草稿、模拟 DeepSeek 已有草稿各答对 10/16 题，子项 28/35，知识库 11/16。首轮记录见本机 `runtime/deepseek-audit-20261228/multi-before.json`。M02 的武汉咨询误改深圳草稿，M08、M12 在空会话误建草稿。M06 遗漏超标流程，M07 把二等座车票的材料问题误判为席别咨询，M11 漏答往返合计次数。`pytest -q backend/tests/test_policy_topics.py` 7 失败、10 通过。Playwright 桌面 `--grep "插问外地"` 1 项失败，复现改写草稿。当前契约已规定按独立主题检索，修复限于识别问题和区分询问与陈述。

- **B06、B10 首次修正**　区分住宿限额提问、往返计数与材料清单，并把凭证要求和席别限制分开。17/17 项后端用例和桌面、窄屏的插问复测 2/2 通过。预先留出的 N01–N08 首测各路径 6/8，空会话子项 14/17，已有草稿的两条路径各 15/17。N05 把“超出住宿标准”误判为查询上限，N07 未答人工复核。记录保留在 `multi-reserve-first.json`。T01、T10、T29 追加超标条件、复核去向与实际限额提问的对照用例。

- **B06、C06、C08 回归结果**　超标条件与材料单问的 4 个对照用例先失败，再全部通过。M01–M16 与 N01–N08 合计 24 题按原题复测，三条路径各 24/24，子项各 52/52。初跑与复测分开保存。主题、检索、对话、模型、复核等 8 个测试文件通过 142 项。加强逐段断言后 `pytest -q backend/tests/test_policy_topics.py` 通过 28 项，含另外两个边界对照。新题不加入原 64 个场景，不作为模型准确率。离线 `python -m evaluation.run --split dev --variants B0 workflow --tag dsfinal --out runtime/deepseek-audit-20261228` 和对应 test 的工作流 21/21、43/43，B0 Recall@3 为 87.50%、96.67%，测试 Recall@5 为 100%。`python -m evaluation.audit --release` 核对 32 份历史报告与 576 条明细。

- **B06、B09、B10、C03 追问验收计划**　追加 T01、T02、T10、T14、T16、T18、T20、T29。初测 `follow-up-before.json` 中，先问 2026 年 9 月 30 日住宿标准与高铁席别，再只补“深圳”，重置为当前日且漏掉 RAIL。已有草稿时，二选一城市的答复还可能更改目的地。要求保存上轮有效查询条件，跨重启仍可继续，按当前权限重查条款。其他会话、不同任务、表单编辑与明确更正不套用上轮咨询。先补契约说明、示例和失败测试。

- **B06、B09、B10、C03 追问修复**　`py -3.11 scripts/frontend.py run api:types` 已同步消息接口说明，输入输出字段不变。`pytest -q backend/tests/test_policy_topics.py -k followup` 首次 5 失败、1 通过。将受限查询条件绑定至上一轮和当前会话版本后复跑 6/6 通过。独立脚本再次验证“9 月 30 日 → 深圳 → 10 月 1 日”，正确从 v2.0 切换至 v2.1，RAIL 仍可见，补武汉时原草稿为深圳第 2 版。追加 T02、T12、T16、T18、T20、T29 验收，检查跨上海零点、制度冲突、模型消息中的无关费用字段和实际页面刷新。

- **B06、C03、C08 追问与信息隔离**　上一轮 `py -3.11 scripts/verify.py` 通过 339 项和 13 个子测试、20 项 Vitest、74 项浏览器用例。追问改动后，规则、模型、契约、历史升级等 11 个测试文件通过 178 项。新增跨日和模型请求体测试起初 2 项失败，“今天”被当作城市，插问还附带了活动草稿的数字。修复后 `pytest -q backend/tests/test_policy_topics.py backend/tests/test_policy.py -k "followup or t18"` 9/9，`py -3.11 scripts/frontend.py run test:e2e -- --grep "刷新后补城市|插问外地"` 4/4。上海自然日、重启、冲突、停用、插问、表单修改与另开任务均已覆盖。[评测说明](evaluation.md)列出首测和复跑的不同口径。

- **D01、E04 本机运行**　自动审批未放行向原 8000 控制台发送中断后重启的命令，未改动该进程。为避免干扰旧会话，在独立的离线库启动 8002，运行 `py -3.11 scripts/smoke.py --port 8002` 和默认端口冒烟检查，均通过首页资源、离线健康、登录、技能和评测。新服务的接口说明已验证。8002 是本轮临时演示端口，项目默认端口仍为 8000。未在个人库运行写入式验收。

- **C06、D01、D02、E04 追问版复验**　`py -3.11 scripts/verify.py` 返回 0。Python 347 项及 13 个子测试、Vitest 20 项、Playwright 76 项（桌面和窄屏各 38 项），本套件 0 失败、0 跳过。T23 自动操作耗时分别为 1.76 秒、1.86 秒。依赖检查、Ruff、OpenAPI 36 个操作、9 个 JSON、5 个 SSE、19 个非法反例、前端类型和生产构建均通过。用 `--tag dsrelease` 再跑开发与测试集，工作流仍为 64/64，四项金额 23/23，工具与参数 56/56，0 未授权写入。原始 B0 和 32 份归档报告未改动。

- **D02 首次试打包**　`py -3.11 scripts/package_source.py` 清单 308 个源码文件。对比上次交付 302 个文件，新增 6 个、修改 32 个、没有删除。试打包在含中文、空格及百分号的独立目录解压，以现有依赖验证无密钥退出、模拟工具配对、深圳改价与本人确认、重试、重启后追问日期，再打包字节相同。临时配置与测试库均未混入。复跑模型用内存模拟响应，没有新增计费请求。未在本轮重新运行外部模型质量评测、向量与重排权重、PostgreSQL、Redis、Docker、远端 CI、macOS/Linux 和真机测试，这些需要独立的模型、服务或平台环境。下一项为独立盲测，优先区分短问题中的缺信息、范围外与检索缺证据。

- **B06、C06 交付冒烟发现**　完整回归已通过，但在实际 8002 另查单主题，`超出住宿标准要怎么处理？` 聊天命中 FLOW，知识库返回 `no_evidence`。`住宿费超过限额了，怎么处理？` 还会误选住宿金额。T01、T10、T18、T29 追加两种句式、显式类别、地区、停用条款和筛选上限对照。先更新搜索契约与示例，保持原始 B0 不传推断类别。此前 ZIP 留作本轮预检包，最终以复验后的新目录为准。

- **B06、C06 单主题复测**　3 个追加用例初跑全部失败。自动识别类别后补足制度词，仍保持显式类别和 B0 的原查询。追加未覆盖城市后又复现地区丢失，改成只移除候选城市末尾的比较词。5 项定向检查通过。确认 8002 临时服务空闲、无个人会话后，仅更新该演示进程。再次执行 `py -3.11 scripts/smoke.py --port 8002`，直接核对 13 组知识库搜索全部符合条款和范围预期。独立评测 `--tag dssearch` 工作流 21/21 和 43/43，0 超时、0 未授权写入，原始 B0 检索指标不变。24 道组合题的三个路径各 52/52 子项符合预期，单主题的追加对照不并入该分母。

## 2026-12-29 · D01、D02 交付复验

- **T12、T16、T20**　核对 308 个候选文件，完整源码与前一轮复测包的哈希一致。上轮 `py -3.11 scripts/verify.py` 最终日志确认 Python 350 项和 13 个子测试、Vitest 20 项、Playwright 76 项（桌面、窄屏各 38 项）全部通过，无失败或跳过。T23 自动操作 1.89 和 1.87 秒，类型与生产构建通过。另用工作区已有解释器测试全新解压副本，78 项通过、1 项失败。命令行单测依赖源码目录内已有 `.venv`，与干净源码包的结构冲突。仅修正测试夹具，分别验证缺少环境时的安装提示、模式互斥、参数转发和密钥隔离。启动程序的安装检查保留。

- **D01、D02 已收尾**　将临时安装路径和子进程替身放进单测，保留真实启动时对本地依赖的检查。新解压目录使用现有 Python 解释器运行 `python -m pytest -q backend/tests/test_deepseek.py backend/tests/test_policy_topics.py backend/tests/test_review_roles.py backend/tests/test_contract.py`，79/79 通过。Ruff 检查、格式检查、空设备和管道无密钥退出、解压后重新打包字节一致均通过。仅调整测试夹具，未重复执行已通过的整套浏览器回归。再次运行 `py -3.11 scripts/smoke.py --port 8002` 通过。无新增计费请求。交付目录 `runtime/release-deepseek-20261229-verified/` 含源码 ZIP、差异表、全量文件哈希和校验和，较 302 文件基线新增 6、修改 34、删除 0。未初始化 Git，未对外发布。

## 交回后验证

- **D02 / E04 对比**　逐条核对交回清单 299 条，解压内容与 ZIP 一致。交回时源码共 295 项，对交出基线新增 197、修改 73、相同 25。唯一未带回的原交接记录保留在本项目。未混入历史压缩包、聊天内容或个人运行数据。原版重跑 72 项 Python 测试和 13 个子测试、7 项 Vitest、类型与契约检查通过。
- **B12 / C03 / E02a 兼容**　先用原工作区、历史 P0、历史 P1 的实际代码在隔离目录各建立一份有待补草稿、可确认申请、反馈及工单的数据库，再复制后升级。T05、T13、T15、T20、T21、T25、T28、T35、T36 的相关断言通过。旧确认重放均返回 200 原单号，原票据快照不变，改价后仍有 860 元待核，旧申请可另建一单。重启、企业隔离、外键及完整性通过。未改动原库。
- **B15 / E04 首轮**　Windows 3.11.9 与本地 Node 24.24.0 在隔离目录按 `scripts/setup.py` 安装，生产构建成功。Pytest 257 项和 13 个子测试、Vitest 20 项、接口类型同步检查通过。Playwright 设 3 次失败即停，3 失败、1 中断、60 未跑。T03、T12、T14 等在测试服务启动时被拦截。Python 的 Windows 事件循环创建内部通信套接字触发了测试的外连禁令。下一步先初始化事件循环，再在应用开始前启用禁令，复测 T01–T42 中的浏览器用例，重点检查 T20、T23、T24、T39–T42。

- **B15 / E04 修复与复跑**　测试服务先创建 asyncio 事件循环，再在应用启动前安装审计钩子。未放开请求阶段的网络限制。交回版本的 64 项浏览器用例在 Windows 全部通过（桌面、窄屏各 32 项，用时约 2.8 分钟）。T23 自动操作分别为 1.93 秒和 2.41 秒。主目录已按相同依赖锁升级，独立目录和主目录的生产构建生成相同资源文件名。
- **B11 / B12 / B13 / E02a 追加验证**　T17、T20、T21、T24、T28、T30、T35、T36。三个旧库各再用次日时钟启动，旧单重放不变，但昨天的可确认申请在 GET 仍有预览引用，到提交才收到 409 POLICY_CHANGED。先扩展契约和失败用例，再将过期提示提前到只读预览，保留提交事务中的二次核对。

- **B11 / B12 / B13 / E02a 修复与复跑**　`pytest -q backend/tests/test_upgrade.py` 初跑 3 通过、3 失败，出差与报销跨日、制度停用均仍能获得确认引用。列表和详情现在共用只读预览，对未关闭且可确认的版本核对申请日、制度摘要、金额、材料与路线，Vue 区分中断、跨日及规则变化。按契约重新生成前端类型。加上 `backend/tests/test_contract.py` 后 8 项通过。生产构建和跨日、重启、预览后制度停用的 Playwright 定向复测 6/6 通过。三个历史库各做同日、次日两组复跑，均升级至 `0004_sandbox`。昨日缓存的引用返回 409，主动重算后 201，已建工单均可原样重放。下一步复核 T20、T23、T35–T42 的 Windows 路径、端到端运行及离线评测。

- **B03 / E04 安装路径**　T20。在含中文、空格与 `100%` 的临时路径升级，Alembic 首次定位迁移目录时抛出 `invalid interpolation syntax`。对传给 ConfigParser 的目录转义百分号后，`pytest -q backend/tests/test_upgrade.py -k unicode` 通过，初始迁移、升级、重复迁移和 SQLite 完整性均正常。Ruff 发现新测试的一处导入顺序问题，已整理。
- **C06 / E01 / E03 复跑**　离线执行 `evaluation.run --split dev` 与 `--split test`（B0、workflow）。B0 的 Recall@3 分别为 87.50% 和 96.67%，Q18、Q22 仍有依据缺失。确定性工作流 21/21 和 43/43，未授权写入 0。无模型的 `evaluation.review_probe` 单流程、串行、并行各 6/6。历史报告 `evaluation.audit --release` 核对 32 份、576 条明细。追加 T36、T39–T42 检查时，三个旧库在次日均能完成复核，但无法预览模拟投递。下一步区分待确认申请和已提交工单的业务日期。

- **E03 修复与复跑**　两项次日投递测试初跑失败。改用快照中材料和流程共同记录的原申请日，再从当前已启用的受信条款独立复算。缺失、矛盾、非法日期或停用条款不允许投递。升级、契约、沙箱三文件合计 24 项通过。三个旧库的独立副本均于次日复核、本人确认、重放、撤回并重启。每库 1 张原单、1 次投递、4 份回执、2 条通知，原快照及原库未变。下一步补 T17、T20、T25、T27 交接遗留项，区分表单修改前后的回答与当前金额。

- **B09 / B13 历史回答和当前金额**　先在会话测试复现缺少版本关联，再从原有 `draft_ready` 事件读取 `draft_origin`。只查本页回复，旧库不补写。测试覆盖分页、表单修改、刷新、确认后保留历史回答。升级、契约、对话 26 项通过。双端定向 8/8 通过，查看截图发现窄屏首屏只有旧金额。把修改后的版本卡片移至原回答之前，新增首屏可见和确认后金额断言，再跑改价、补票据与 T23 共 6/6 通过。
- **D01 / E04 回归计划**　保留原 Ubuntu 验证，给本地 CI 配置增加 Windows 任务，Compose 检查限 Linux。未推送或触发远端任务。下一步在主目录执行 `py -3.11 scripts/verify.py`，核对契约、类型、构建和全套双端回归，再从干净源码包启动并运行 `scripts/smoke.py --exercise-empty`。

- **D01 / E04 第一轮完整检查**　`py -3.11 scripts/verify.py` 退出码 0。Pytest 269 项和 13 个子测试、Vitest 20 项、Playwright 66 项（桌面与窄屏各 33 项）通过。T23 自动操作 4.02 秒、2.79 秒。锁文件检查、Ruff、OpenAPI、前端类型和构建通过。独立 ZIP 在含中文、空格和百分号的目录安装。空白库使用 18406 端口完成 HTTP 验收，重启恢复了 10 条消息、4 个来源版本、1 张工单、4 份回执、8 条审计、2 条未读通知。本机旧开发库带 WAL 的副本仅有 6 份制度资料，迁移与重复迁移正常。发现 Windows 默认重定向混用 GBK 和 UTF-8，后续修复命令行输出并补 D01 回归。

- **D01 / D02 / E04 最新回归**　Windows 默认重定向曾使安装、打包、冒烟检查的 3 项中文输出断言失败。统一重定向编码，保留已设的 `PYTHONIOENCODING`。默认 UTF-8 复测及显式 GBK 对照各 3/3 通过。完整 `py -3.11 scripts/verify.py` 复跑通过 272 项 Pytest、13 个子测试、20 项 Vitest 和 66 个浏览器用例，T23 自动操作 2.42 和 3.09 秒。新目录按锁安装后，发布、升级、沙箱定向检查 37/37，独立运行与重启通过。两份重定向日志均按 UTF-8 完整解码。
- **B06 / C06 交付前加测**　T01、T02、T10、T18、T29。在无模型的问答入口加测 8 组材料、住宿、席别、退房日与范围问题，初次 6 组的引用集合与预期相符。上海住宿标准与高铁席别只答了席别，长沙住宿上限与退房日只答了退房日。知识检索还会混入未问到的其他类别。先补充契约说明和两端断言，修正应用侧主题筛选，保留原始 B0 与既有报告。
- **B06 / C06 复跑**　`pytest -q backend/tests/test_policy.py -k "multiple_policy or mixed_topics or t18"` 初次 8 失败、3 通过。修改主题识别与候选筛选后，制度问答、检索、契约三文件共 33 项通过。8 组诊断问题在聊天和知识库分别 8/8 通过，Playwright 组合咨询、冲突、会话保留和历史日期共 8/8 通过。独立 B0 和工作流重跑结果不变。原始报告与语料未变。下一步用现有缓存升级含 0.4.0 模拟数据的副本，检查两家企业库和重启，再跑完整验收。

- **B06 / D02 / E04 最终复验**　有完整依赖缓存的 0.4.0 副本在禁用包索引和 npm 联网后运行 `py -3.11 scripts/setup.py`，定向检查 50/50。两家企业数据库在重启前与备份逐字节相同。该独立目录先用 `py -3.11 scripts/start.py --demo --port 18406` 和 `py -3.11 scripts/smoke.py --port 18406 --exercise-empty` 完成空库验收，升级后重新启动，使用普通只读检查核对 10 条消息、v1–v4、1 张 1820 元待审工单、1 次已撤回投递、4 份回执、8 条审计及 2 条未读。另一企业工单和未读均为 0。
- **D01 / D02 / E04 全套结果**　主目录运行 `py -3.11 scripts/verify.py` 退出码 0。Pytest 282 项及 13 个子测试、Vitest 20 项、Playwright 68 项（桌面与窄屏各 34 项）全部通过，套件内 0 失败、0 跳过。T23 自动操作为 1.83 秒与 2.18 秒，不代表人工操作耗时。依赖检查、Ruff、OpenAPI 的 36 个操作、9 个 JSON 和 5 个 SSE 样例、19 个非法反例、前端类型、生产构建、报告和源码清单通过。默认端口 8000 启动后运行 `py -3.11 scripts/smoke.py`，首页、资源、状态、登录、8 项技能与评测可用，默认账号没有验收工单，上海组合查询同时命中 TRAVEL 和 RAIL。
- **本轮未运行**　Windows 本机没有配置真实模型服务、向量和重排权重、容器及独立 PostgreSQL、Redis 服务。T37、T38 的真实组件数据沿用交回报告。未向远端推送，未触发 GitHub Actions。窄屏由浏览器模拟，未用实体手机或 macOS 复验，未做人工计时。真实财务操作、票据验真及外部消息不属于模拟项目范围。

## 交回包原始验收记录

**2026-12-27 · 0.4.0 已完成 A–E 五阶段的本地验收。** [开发计划](development_plan.md)最后一项为 P2 的 E04，覆盖[验收矩阵 T01–T42](acceptance.md)。下文保留每轮失败、修复和复测，以及 P1、P0 的原始验收记录。

[启动](../README.md) · [环境与升级](environment.md) · [深圳 1820 元案例与代码导读](p2.md) · [操作演示](demo.md) · [评测](evaluation.md) · [未验证环境](preflight.md)

| 任务 | 交付与核验 |
| --- | --- |
| E01 协作复核 | 在同一批 6 张工单上对照单流程、串行、并行和本机模型规划。四组均符合预期，单流程耗时最低。角色只能读授权字段，不能建单。 |
| E02 企业隔离 | 两家模拟企业分别存储。非空 SQLite 与 PostgreSQL 往返比对 27 张表。Redis 三轮测速未显示稳定收益，保留默认 SQLite。 |
| E03 本地财务沙箱 | 复核通过后须由本人另行预览、确认。回执丢失时沿用事件号重试，避免重复收件。撤回保留历史，原工单仍为待审核。 |
| E04 交付回归 | 两套 Python 环境各 257 项测试与 13 个子测试通过。20 项前端单元测试、64 项 Chromium 用例、64 条离线工作流样本通过。升级、容器、重启与原键重放通过。 |

当前交付以本机演示和虚构数据为限。没有接入真实身份、财务审批、付款或外部推送。实测平台为 Linux x86_64，移动端用 Chromium 窄屏模拟。Windows、macOS、实体手机、远端 CI 和人工试用仍待独立验证。

## P2 实施记录

- **开始**　工作区非 Git 仓库。对照 P1 交付包检查 CRC 及 245 个文件，无字节差异。保留原库、P0 与 P1 压缩包。继续使用受控 Python 3.11、Node 24 和 Docker。已拉取 PostgreSQL 17 与 Redis 7.4 官方镜像，解析 MCP、psycopg 与 redis-py 的锁文件约束。先定接口、写失败用例，再开通受限的复核图和两家企业，最后完成财务沙箱及完整回归。

- **E01a 契约与先测**　`uv pip compile --universal` 在两份原锁基础上各追加 12 条含平台条件的依赖，未升级原依赖。`pip check` 通过。`tests/verify_contract.py` 验证 35 操作、8 组 JSON、5 组 SSE 和 12 组反例，已生成前端类型。`pytest backend/tests/test_collaboration.py backend/tests/test_tenants.py` 在尚无复核路由时 6 项失败，均为预期的 404。下一步实现私有版本、受限角色与企业隔离。

- **E01a、E02a**　登录凭证关联模拟企业，业务请求从身份解析独立数据库。`test_foundation.py test_boundaries.py test_tickets.py` 共 16 通过。增加 `0003_review`、角色投影、MCP 和版本重检后，最初 6 项的 3 项已通过，余下 3 项已验证复核结论，停在尚未实现的沙箱表与入口。`pytest backend/tests/test_review_roles.py backend/tests/test_tenants.py` 共 10 通过，含错角色、模型请求写入、超时、SDK 中断和改图并发。

- **E01a 对照**　`python -m evaluation.review_probe --model --output runtime/review.json` 对同一组改价、超额、跨月、仅住宿、仅交通、预算共 6 张合成工单执行 4 条路径。单流程、规则串行、规则并行、模型规划并行各 6/6 符合预期，逐项一致。TestClient 请求耗时中位数为 9.29、61.48、66.25、3135.41 毫秒。模型为本机 Qwen3-1.7B，12 请求，1434 输入、84 输出 token。只让模型提议检查顺序，未让它给出金额。另用官方 MCP 1.30 客户端启动独立 stdio 材料服务，协商 2025-11-25，正常读取成功，建单请求被拒绝。详见[记录](../evaluation/results/probes/review.json)。已停临时推理服务。

- **E02 缓存与双库**　临时栈启动真实 PostgreSQL 17.12 和 Redis 7.4。两库用相同本地员工号和同一幂等键各建一张标准内 1820 元工单。两种交叉连接均被 PostgreSQL 拒绝。Redis 的 reports 账号拒绝越界键，手动把两组缓存各换成空数组，重新读取后均从 SQL 恢复 32 项。首次联调文档查询报 GroupingError，补上传日期分组并显式空值排序后，两家企业上传、重建、停用与隔离通过。SQLite 专项首次 19 通过、释放 FakeIndex 时 1 个错误，改为只释放生命周期实际取得的资源。`pytest backend/tests/test_tenants.py backend/tests/test_documents.py backend/tests/test_retrieval.py backend/tests/test_report_cache.py` 21 通过。

- **E02b 往返与负载**　`pytest backend/tests/test_transfer.py` 从尚无模块的 2 失败，到中途异常、原件损坏与只读副本共 2 通过。`python -m evaluation.storage_probe --output runtime/storage.json` 在独立临时环境跑通 PostgreSQL 迁移、退回 0002 后重升、非空 SQLite → PostgreSQL → 新 SQLite 逐表复核及 1 份上传原件验证。两家同时使用相同本地用户号与键，每家四路并发各返回 1 个 201 和 3 个 200。停 Redis 后读数正确。读取 32 份摘要的每组实跑 4 并发、40 个 TestClient 请求，SQLite、PostgreSQL 直读、Redis 热读约 50.51、59.97、47.11 请求/秒，见[首轮记录](../evaluation/results/probes/storage-first.json)。小样本下没有证据支持默认开启缓存。**E03 先测**　`pytest backend/tests/test_sandbox.py` 初始 5 失败，尚无投递接口。

- **E03 后端**　新增 `0004_sandbox`、本机双通道收件、待发事件、回执、撤回和已读接口。`pytest backend/tests/test_sandbox.py` 8 通过。故意在财务收件后丢弃应答，再以原事件号补发，取回同一回执。站内信写入后丢包的三路并发重试也只产生 1 条通知。另覆盖重启、权限、事务中止与并发撤回。契约核对通过 35 操作、8 组 JSON、5 组 SSE、19 组反例。`pytest -q --tb=short -ra backend/tests tests` 243 通过，13 个子测试通过。下一步接工作台与完整双库复跑。

- **E02b × E03**　更新 `evaluation.storage_probe` 后以新随机项目实跑 `0004_sandbox`。27 表及 1 份模拟上传原件双向比对一致，恢复的已读状态、审计和撤回后原键重放一致。两库各 4 路建单、投递分别只创建 1 次。模拟丢财务回执，4 路重试取得原回执，4 路撤回后每家仅 4 个收件回执、2 条站内通知，含失败共 9 条审计。缓存坏值、越界访问和断连均如预期。第二轮 SQLite、PG、PG 加缓存为 51.79、44.72、63.70 请求/秒，与首轮排序不同，不能推断稳定收益。见[第二轮原始数据](../evaluation/results/probes/storage.json)。已移除本轮临时卷。

- **E04 工作台初验**　`scripts/frontend.py run build` 通过。`run test:e2e -- p2.spec.ts` 首轮 5 通过、1 失败。窄屏换企业会自动收起侧栏，测试仍按可见按钮查企业名超时。调整为核对侧栏绑定的企业名，再断言实际会话、流程和未读数。新增独立收件端丢包、人工补发、并行窗口改图和超标禁投的桌面与窄屏用例。

- **E04 模拟与恢复**　第二轮 `run test:e2e -- p2.spec.ts` 共 10 通过。两套 Chromium 视口验证建单、复核、串并行切换、版本恢复、旧预览拒绝、换企业、凭证续签、投递响应丢失、收件端丢包、重启、撤回和已读。另查 320 像素宽下编辑图是否横向溢出。`run api:types` 已同步。`npm test` 18 通过，`test_tenants.py test_contract.py test_foundation.py tests/test_schema.py` 14 通过、3 个子测试通过。补齐带凭证的健康检查选择企业，避免主库索引警告带入分库。`test_release.py` 9 通过，复算两轮存储报告和真实模型对照。8765 上独立临时库执行 `scripts/smoke.py` 对应检查，草稿 v4 1820 元，复核、撤回和跨企业隔离符合预期。

- **E04 升级与双库命令**　从 P1 0.3.0 实际验收的非空测试库取副本，包含 v4 工单与 32 项评测。`0002_knowledge` 在副本升级到 `0004_sandbox`，旧键重放后快照相同，复核通过，第二家企业不可读，原测试库仍为旧版。干净副本按 `services.py up` → `-m scripts.transfer to-postgres` → `services.py start` 实跑两企业 235 行和 60 行，退回新 SQLite 并分别启动新、原两库复查。已有目标均拒绝覆盖。首次退出组件模式打印 KeyboardInterrupt，移除多余进程层并准备复跑。

- **T36 向量复测**　`python -m evaluation.tenant_index_probe --output runtime/tenant-index.json` 使用本机 bge-small-zh-v1.5 和 bge-reranker-base。每家 6 条内置资料，上传同名不同文档，各重建两次后分别 7 个向量，重启新增编码均为 0。在重启前、重启后和一家停用后比较两家、两天、四种检索方式，[48 次查询](../evaluation/results/probes/tenant-index.json)无串库或停用后命中。

- **T42 订阅和环境复核**　从 `test_t42_personal_pulse_isolated_and_replay_safe` 预期 404 开始，补齐独立的 `/inbox/events`。`pytest backend/tests/test_sandbox.py backend/tests/test_contract.py` 12 通过，契约共 36 操作、9 个 JSON、5 类对话 SSE 示例和 19 组反例。站内信变化流单独验证，含限额和释放。前端 `api:types`、20 项 Vitest、严格类型检查与构建通过。`p2.spec.ts` 桌面与窄屏共 12 通过，含两窗口同步收件、已读和撤回。核对 9 张实拍界面。Vite 5173 代理至 8765 和后端直接托管均实跑独立空库，完整对话 SSE、32 份历史报告、复核和撤回成功。代理指向自身被拒绝。继续核查组件脚本首次错误端口与真实缓存过期。

- **T37、T38、T42**　`test_transfer.py` 新的 6 个配置反例首次 4 失败。修正端口校验、损坏配置提示和已有文件保护后该文件 8 项通过。`python -m evaluation.storage_probe` [第三轮](../evaluation/results/probes/storage-final.json)再次通过非空 27 表迁移、回滚、双企业并发及丢包重试。用 Redis SET PXAT 将测试键提前到期，两家均成功回源。停止 Redis 后继续确认一张新单、复核、收件和站内通知，另一家企业的订阅标识不变。SQLite、PG、PG 热缓存实测 49.43、45.48、40.78 请求/秒。已移除该轮随机容器和测试卷。

- **E04 两轮断线回归**　用 `p2.spec.ts -g 'T42 两个页面'` 模拟早于工单打开的收件页。增加知识库和对话跳转后首轮桌面失败，读取会话会卸载提醒组件。将挂载条件从会话加载改为登录状态，两种视口通过。再丢弃首次收件列表响应，首轮桌面一直停在网络错误。修正为读到列表才记为已同步，新握手可补读，两种视口均通过（32.3、38.5 秒）。`test_release.py test_sandbox.py` 21 项通过，另用 `evaluation.review_probe --check` 复算四路历史实测和 `--output` 跑通无模型三组各 6 单及独立 stdio。

- **E04 干净安装与命令复跑**　从候选包分别在 Python 3.11.18、3.12.14 运行 `scripts/setup.py`，安装与构建成功。对照 P1，保留全部原路径和 25 个接口，新增 11 个。登录请求省略企业仍进入首库，响应新增必填 `tenant`，严格校验旧响应的自定义客户端应一并更新。组件模式在独立的 8766 上实跑 SQLite → 双 PostgreSQL → 停止再启动 → 两份新 SQLite → 原库。两家往返各 235、60 行，拒绝占用的目标。五次 Ctrl+C 均正常退出，未再打印异常。原单、撤回、通知、第二家独立会话均通过，已移除本轮临时卷。

- **E04 容器**　对候选包执行 `docker compose -f compose.yaml -f compose.ca.yaml build`，BuildKit 临时挂载本机可信 CA。新项目仅映射 `127.0.0.1:18995`，UID 10001，应用根文件系统只读。`up --wait`、实机回环自检、单流程与 MCP、模拟投递与撤回、第二家隔离、`restart`、旧令牌失效与原键重放均通过。32 项评测，只有 1 张工单、4 个事件、4 份回执、2 条站内信、8 条审计。SQLite 完整性和外键校验通过。结束后删除本轮新建的测试容器、网络和卷。

- **E04 独立安装回归**　在含中文及空格的两个干净路径解压同一候选包。Python 3.11.18 运行 `python3.11 scripts/verify.py`，Python 3.12.14 独立运行 `.venv/bin/python -m pytest -q -ra backend/tests tests`，均为 257 项和 13 个子测试通过，耗时分别为 185.79、172.79 秒。另执行 `python3.11 -B -m unittest discover -s tests -v`，21 项通过。依赖检查、Ruff、OpenAPI 3.1、36 个操作、9 组 JSON、5 类对话 SSE 和 19 组反例通过。3.12 额外安装 `backend/retrieval.lock`，复跑索引、双企业 48 次检索和 MCP 独立进程，三条无模型复核路径各通过 6/6。两套环境分别在 8765 上核对默认禁用演示身份、启用演示后的 v4 工单、重启重放、登出及数据库完整性。

- **E04 前端与评测**　Node 24 下生成类型比对、20 项 Vitest、类型检查和生产构建通过。Chromium 桌面与移动视口合计 64 项通过，用时 5 分钟。T23 自动操作分别为 6.27 和 6.48 秒，未做真人计时。`python -m evaluation.run --split all --variants B0 workflow` 及 `evaluation.audit` 复核 96 行明细，工作流 64/64、金额 23/23、工具与参数 56/56、澄清 23/23、拒绝 8/8，拦截 7/7，越权写入 0 次。另在未配置模型和索引时运行测试集 V0–V3，四项均为 `not_run`，附原因且无虚构分数。模型实测和原有失败仍见[历史评测](experiment_tables.md)。

- **交接核查**　P0 与 P1 原包的散列及 CRC 一致，原运行目录 6 个文件逐字节未改。保留 P1 全部 245 个路径，新增 50 个。80 份原有规则、用例、历史结果及旧版结构等内容未变。校验 5 个阶段、42 项场景、Python 语法、JSON 与文档链接。后续如需用于生产，应先取得独立授权和实际接口契约。

## P1 验收存档

**2026-12-27 · P1 0.3.0，C01–C09 与 D01–D05 已完成本地验收。** 承接已验收的 B01–B16，沿用 G01 的计费、材料与确认规则。原 P0 验收记录保留在本页下半部。下面的实施日志按时间顺序保留中间失败，阶段结果以页首最近一轮核验为准。

[启动](../README.md) · [开发环境](environment.md) · [演示](demo.md) · [深圳改价逐层解读](decisions.md) · [实验原始数据](experiment_tables.md) · [未验证项与交接](preflight.md)

## P1 最后一轮验证

从候选源码包解压到含中文和空格的新目录，没有复制 `.env`、数据库、前端构建产物或依赖。安装利用本机网络及包缓存。日常演示只需要离线规则、关键词检索和 SQLite。复现命令见[环境手册](environment.md)，没有启动第三方托管服务。

| 核验 | 操作与实测结果 |
| --- | --- |
| 本机环境 | Linux x86_64，Python 3.11.18、SQLite 3.53.1、Node 24.24.0、npm 11.21.3。`python3.11 scripts/setup.py` 与 `python3.11 scripts/verify.py` 成功。另用 3.12.14 从相同源码独立安装、构建，Pytest 214 项及 13 个子测试也通过 |
| 接口与构建 | `pip check` 和 Ruff 通过。OpenAPI 25 个操作，5 组 JSON、5 组 SSE、12 组非法输入通过核对。生成类型与契约一致，`vue-tsc --noEmit` 和 Vite 生产构建通过 |
| 自动化测试 | Pytest 214 项通过，13 个子测试通过。Vitest 14 项通过。Playwright 52 项通过，桌面和手机模拟各 26 项，均覆盖 [T01–T30](acceptance.md)。以上测试 0 失败、0 跳过。T16 异常为受控模拟 |
| 首次旅程 | Chromium 1440×900 用时 5.09 秒，390×844 触屏模拟用时 6.04 秒。从页面就绪到确认、刷新和额外的境外咨询。计时不含安装、启动、阅读或讲解 |
| 运行与恢复 | 本机 8000 已占用，本次用 8765。未显式启用时演示登录不可用。开启后实跑 SSE、改价、本人确认、重启、旧令牌失效、重新登录与原键重放。Compose 另用 18994 及独立卷，受管网络用可信证书临时挂载构建。两条路径中各自的草稿 v4 均为标准内 1820 元，重试后各 1 张待审核模拟工单。测试进程已停止 |
| 固定样本回归 | `python -m evaluation.run --split all --variants B0 workflow` 后复算。工作流 64/64、金额四项精确匹配 23/23、工具及参数 56/56、拒答与冲突 8/8、追问 23/23、保护 7/7、越权写入 0。各分母可重叠，已见题只说明回归。关闭模型另跑 V0–V3，4 份均标未运行、有原因、无分数 |
| 真实模型 | `python -m evaluation.audit --release` 复核 [32 对报告、576 条执行明细](experiment_tables.md)。Qwen3-0.6B 独立问答 384 次请求无错误，第三轮 V2 测试 20 题中 12 题至少一项自动检查失败，引用集合匹配 11/15、拒答与冲突 0/5。独立问答与应用中的受控输出分开评测。另见[五轮实际工具调用](../evaluation/results/probes/qwen-final.json)和[不可信资料隔离](../evaluation/results/probes/reference.json) |

**范围与下一步**　未在 Windows、macOS、实体手机、其他浏览器内核或远端 GitHub Actions 上执行。未做真人计时、人工评分或真实企业验证。建议下一轮用新问题盲测拒答和多条款一致性，人工检查结论能否逐句从证据推出。保留当前演示默认值。未建仓、选许可、推送或开放公网，P2 仍为规划。

## P1 交付索引

| [计划](development_plan.md) | 交付与关键证据 |
| --- | --- |
| C01 | [兼容客户端](../backend/app/providers/chat.py)及[五类提示词](../backend/app/prompts/__init__.py)。[协议测试](../backend/tests/test_model.py)覆盖结构化输出、字段核实和降级 |
| C02 | [条件图](../backend/app/workflows/graph.py)、[受限工具请求与回传](../backend/app/agents/advisor.py)。[实测与复跑方法](models.md)区分真实服务和模拟故障 |
| C03 | [资料管理](../backend/app/services/documents.py)，[文档回归](../backend/tests/test_documents.py)。管理员可上传、更新、重建和停用，普通上传仅作参考 |
| C04 | [向量索引](../backend/app/rag/index.py)、[RRF 与重排](../backend/app/rag/ranking.py)、[512 维本机验证](../evaluation/results/probes/local-index.json)。权限与日期先于相似度 |
| C05 | [64 条合成样本](../evaluation/data/cases.jsonl)、[校验与场景分离](../evaluation/dataset.py)、[小样本公式测试](../backend/tests/test_evaluation.py) |
| C06 | [离线基线与工作流](../evaluation/run.py)。原始与同样本复测分别保留，金额和工单结果单列 |
| C07 | [三轮问答对照](experiment_tables.md)、[局限与失败](evaluation.md)、[只读复算](../evaluation/audit.py)。未进行人工评分，测试集已用于排查 |
| C08 | [本人运行与技能契约](../frontend/src/components/Diagnostics.vue)、[反馈归属检查](../backend/tests/test_diagnostics.py)。八项技能中五项可由模型请求，提交只能由用户确认 |
| C09 | [评测中心](../frontend/src/components/Evaluations.vue)支持按版本、集合、方案、批次和失败环节检查。当前开关与历史记录分离 |
| D01 | [安装](../scripts/setup.py)、[容器](../compose.yaml)、[持续集成](../.github/workflows/ci.yml)。安装后演示无需外部模型。本机执行，远端未触发 |
| D02 | [离线验证入口](../scripts/verify.py)、[T01–T30 索引](acceptance.md)、[旧库升级](../backend/tests/test_upgrade.py)。桌面和手机均使用 Chromium |
| D03 | [真实截图与两份演示提纲](demo.md)。计时为自动化操作，不含真人阅读。未制作视频 |
| D04 | [学习与面试](interview.md)涵盖七个动手实验、十个追问及三个岗位要点 |
| D05 | [八项自查](preflight.md)、[发布清单检查](../scripts/package_source.py)与[已核对报告摘要](../evaluation/results/reports.sha256)。作者决定仓库、可见性与许可 |

## P1 实施记录

- **接续位置**　原件与工作区逐字节核对 P0 包内 115 个文件，CRC 正常，项目根目录无 Git。Python 3.11.18、Node 24.24.0 和 Docker Compose 可用。未配置项目专用模型地址或凭据。优先在独立目录准备可选本地模型，演示默认关闭外部调用。
- **实施顺序**　C01–C02 先验证 T16 的结构化协议、T12/T15 工具权限和 T20/T24 恢复。C03–C04 覆盖 T01–T03、T10、T12、T15、T18、T19 的资料生命周期和检索。C05–C07 固定语料、样本和评测分母，再执行对照和迭代。C08–C09 把本人执行、反馈和真实评测结果接到工作台。D01–D05 补容器、CI、全矩阵、截图、演示和面试材料。

- **C01 先测**　`uv pip compile --universal` 生成核心和检索两份锁，`python -m pip check` 通过。`python -B tests/verify_contract.py` 验证 25 个操作、5 组 JSON、5 组事件和 12 组非法输入，`npm run api:types` 已生成。`pytest backend/tests/test_model.py` 首轮因 Provider 模块尚未实现而失败。已备好本地 Qwen 与两份 ONNX 权重，存于项目外。模拟故障与实测分开记录。

- **C01–C02 模拟测试**　14 个模型与恢复用例通过，覆盖 T16 的超时、非法结构、并行调用、重复编号、越权、身份注入、引用校验和改价。首次完整回归 152 通过、1 失败，文档列表不应输出未设置的可选属性。修正后 `pytest backend/tests/test_model.py backend/tests/test_contract.py` 13 通过，含新增 HTTP 兼容层、槽位和提示词用例。`python -m evaluation.probe` 首轮使用 1.7B 本地 CPU 推理，单请求 8 秒内未完成抽取或工具选择，3 轮均显示降级、0 工单。分开配置模型调用预算进行复测，单项业务工具仍限 8 秒。

- **C03**　新增迁移 `0002_knowledge`。以空库、虚构 DOCX/PDF 和 Markdown 测试，经历旧入口 404、问答未召回参考资料两次失败，修正后 `pytest backend/tests/test_documents.py backend/tests/test_foundation.py backend/tests/test_boundaries.py` 20 通过。停用后新查询不再引用，旧工单保留快照，停用前预览提交返回 409。相同内容与元数据重送返回原行，更新先解析并建索引，再在一次事务内替换。PDF 与 DOCX 子进程限 8 秒。下一项为 C04 真实中文向量和权限过滤。

- **C02、C04 实测**　Qwen3-1.7B-Q8_0 在本机 CPU 运行。将 `LLM_TIMEOUT_SECONDS=45`、`REQUEST_TIMEOUT_SECONDS=120` 用于实测，首次完整费用链通过，但问答的引用或结论不符被拦截，保留[修正前记录](../evaluation/results/probes/qwen-before.json)。把条款编号和已核对的句子加入输出 Schema 的枚举后复测，预审、改价、制度问答均为 llm，19 次请求中 11 个工具调用逐个配对，0 工单。[实测记录](../evaluation/results/probes/qwen-tools.json)中最长单次请求 17.605 秒，离线模板仍为默认。`python -m evaluation.index_probe` 用两个真实 ONNX 模型、512 维 Chroma 与隔离库验证 4 条检索路径，首次编码 6 条，二次编码 0 条，私有资料重建两次后共 7 条，停用后不可见。[结果](../evaluation/results/probes/local-index.json)与 42 个检索、资料、制度和模型专项回归通过。

- **C05 小样本**　`pytest backend/tests/test_evaluation.py` 11 通过。两条有金标准问题中，一条有两个正确条款、只召回一个进入前三，另一条无命中，第三条本就没有金标准。因此 Recall@3 的分母为 2、宏平均 0.25。校验能拒绝非法日期、未知条款、跨集合场景、空预期、动作与追问标签矛盾。接着扩充固定样本。

- **C05–C07 初次与回归**　`python -m evaluation.dataset` 读取 64 条合成场景，开发 21、测试 43，按族隔离。`python -m evaluation.run --variants B0 --split dev --plain` 定位 Q08、Q10 词汇失配。只加关键词扩展后，8 条开发金标准的 Recall@3 从 0.625 到 0.875。15 条测试金标准均为 0.966667。保留 Q18 误判城市、Q22 多证据问题的失败，组间对照统一使用初版城市候选过滤。工作流首次开发 19/21、测试 40/43，金额全部正确。修复日期短语、验真、待补往返合计时的高铁依据和双主题后，`--variants workflow` 回归 21/21 和 43/43，越权写入 0。已查看过测试集失例，回归仅说明已知问题修复。原报告和再测均在[结果目录](../evaluation/results/reports/)。独立 V0–V3 对照正在跑同一 Qwen3-0.6B 模型。

- **C08–C09 接口**　`pytest backend/tests/test_contract.py backend/tests/test_diagnostics.py backend/tests/test_evaluation.py` 16 通过。开放全部 25 个操作，按角色和本人权限读取 8 个技能、带反馈的运行和本地摘要。未启用或缺少报告时保留空态，非法报告单独跳过。重新生成 `frontend/src/api/schema.d.ts`，继续桌面和手机联调。

- **C08–C09 浏览器**　`pytest backend/tests tests` 上一轮共 183 项及 13 个子测试通过。新加 `p1.spec.ts` 桌面、手机首轮通过 8 项，4 项失败。资料版本选择器也命中了 `zh-bigram-v1`，下拉框用例按选项文本匹配了标签。改为精确版本分隔符和可访问角色后 `npm run test:e2e -- p1.spec.ts -g 'T12|C09'` 两端 4 项通过。T16 三类故障为模拟，实测与模拟在界面分列。

- **C07 第二轮**　首轮 `--variants V0 V1 V2 V3 --tag controlled` 已跑完，同一批 12 个开发问题、20 个测试问题。发现 Q06 正文给出依据，决策却是拒答。独立问答改为先选中文动作、后写正文，映射回原枚举，评分独立。5 个开发样例试跑仍发现 Q10 同时给出一次、两次的矛盾结论，不能把关键词匹配解释为正确答案。启动 `--tag improved --prompt-v2` 全量对照。D01 开始验证本地与容器两条启动路径，之后复测 T01–T24。

- **D01 容器初验**　Python 3.11.18、Node 24.24.0 基础镜像固定摘要。缩小构建上下文，修复容器内依赖下载的代理 CA 验证失败。本机用系统公证书包和 `docker compose -f compose.yaml -f compose.ca.yaml build`，BuildKit 仅安装时挂载，镜像内未保留。`docker compose up --wait -d` 在专用空卷通过健康检查，实际回环 HTTP、草稿 v4、本人确认、重启失效旧凭证、重新登录及同键重放通过。非 root 进程，1 单 1 键，SQLite 完整性和外键检查通过。已写入[CI 工作流](../.github/workflows/ci.yml)，未推送或触发远端。

- **D02 资料回归**　`pytest backend/tests/test_documents.py backend/tests/test_container.py backend/tests/test_stream.py backend/tests/test_dialog.py` 专项 36 通过。先复现停用与发布之间的竞态、历史资料误用今天筛选两项失败，改为引用发布事务中按权限、有效日和原文复核，并用请求日期初筛。已提交的工单快照不受影响。接下来补浏览器逐项矩阵与新的干净包验证。

- **D02 浏览器矩阵**　`npm run test:e2e -- matrix.spec.ts` 新增 8 项一次通过，覆盖双端的 T06–T08、T13、T18、T19、T26、T30。两次并发请求与一次重放只有一个 201，同号 200 两次。V2.1 停用后预览确认返回 POLICY_CHANGED。调整已配对的口径，只有收到后续携带结果的请求响应才记入，提交工具始终隔离。`pytest backend/tests/test_model.py backend/tests/test_retrieval.py backend/tests/test_documents.py backend/tests/test_contract.py backend/tests/test_diagnostics.py` 33 通过，含发布失败后旧版本仍可用。

- **D01 模型复现**　`scripts/fetch_models.py --check embed rerank qa tools` 已对照 6 个实测文件的 SHA-256，另在临时目录从固定修订下载 `embed`，再离线核对通过。启动和安装不调用下载脚本。`python -m evaluation.audit` 首次只读复算 21 对 JSON 与 Markdown，核对 388 条执行明细，待 V1–V3 的第二轮测试完成后检查整组对照。

- **D02–D04 先行检查**　在带中文与空格的新目录从源码 ZIP 装核心依赖，空目录 `python3.11 scripts/setup.py` 通过。初版复验 188 项及 13 个子测试、14 个 Vitest 已通过，继续跑双端。`test:e2e -- journey.spec.ts layout.spec.ts p1.spec.ts --project=desktop --workers=1 -g 'T23|C08|C09'` 4 通过，带截图的自动旅程 12.43 秒。取实际构建的制度原文、费用、演示反馈和评测中心四图，写入[演示脚本](demo.md)、[七个实验、十个追问和三份岗位要点](interview.md)。[决策](decisions.md)增加 ADR-15–19，技术细节与本机配置见[增强能力](models.md)。下一项用最终源码复测，单独报告最后一轮。

- **D02 独立安装第 1 轮完成**　`python3.11 scripts/verify.py` 双端 50/50 通过，0 跳过，T23 从页面就绪到提交、刷新和境外拒答，桌面 9.39 秒、手机视口 10.01 秒。该轮是中途导出的源码，后续新增实验校验和表现层变动仍须用完整交付包重跑。云机端口 8000 已占用，本机实测另用 8765，容器实测另用回环映射端口。

- **C07 第二轮结果与第三轮设计**　独立问答同一测试集的 V2 在 `controlled` 与 `improved` 两轮，动作类型匹配 4/20 → 18/20，引用集合却从 12/15 降到 0/15。Q01 把生效日字段拼成了条款号，还把深圳读成了 350 元。第三轮 `--prompt-v3 --tag anchored` 仅提供检索结果 A、B、C 的可见子集，依然保留空集和所有多条组合。不得读取金标准替模型选证据。首轮只有提示词哈希，第二轮起记录结构哈希，第三轮保存每题动态 Schema 哈希。

- **D02 带数据升级**　从已交付的 P0 源码包单独解压，使用 P0 程序在独立临时库建一张工单、一份未完成草稿。P1 启动自动由 `0001_local_workflow` 升至 `0002_knowledge`。初验错误地预期已确认会话仍有可编辑草稿，改为对照真实旧会话，发现 P1 新增助手消息的 `actual_mode=demo`。限定只允许该项变化后，旧会话、在编草稿、已提交快照与原键重放逐项核对通过。继续改价生成第 6 条草稿版本，仍为 1 单 1 键，SQLite 完整性和外键检查通过。另用新构建重录 390×844 逐晚公式，`layout.spec.ts --project=mobile` 通过。

- **D02、D05 兼容性与审计**　另解压含 28 份报告的中途源码到干净目录。CPython 3.12.14 执行 `scripts/setup.py`、`python -m evaluation.audit` 和 `python -m pytest -q -ra backend/tests tests`，前端类型和构建通过，196 项及 13 个子测试通过。实际回环 HTTP 验证无认证默认关闭、演示建单、重启、重新登录、同键重放、登出与 SQLite 完整性。主目录 `pytest backend/tests/test_evaluation.py backend/tests/test_release.py` 23 通过，含刻意修改逐题答复、金额、依据、动态映射和结构哈希后拒绝汇总。新增 `test_upgrade.py` 验证 0001 历史消息、归属和续问，1 通过。

- **D02 复查 T29**　前两组实测输出暴露 Q10 的回答风险，继续把单题放进有草稿的真实业务流程。`pytest backend/tests/test_model.py` 13 通过、1 失败，动车往返咨询被当成补充费用。`test_inputs.py -k ask_for_rules` 又复现疑问句“一等座吗”导致人工复核。检查 32 个问答里的 5 个同类分支，改为先识别制度咨询，席别提取排除询问和假设。新增双端用例，从待核 860 元出发，在咨询、刷新、补齐声明后检查版本与合计。保留第一轮失败记录，单列复测。

- **D02 复测 T29 和可选安装**　`pytest backend/tests/test_inputs.py backend/tests/test_model.py backend/tests/test_dialog.py backend/tests/test_revisions.py` 65 通过，`test:e2e -- isolation.spec.ts -g 报销中途` 桌面及窄屏 2 通过。问答 32 题分别在有报销草稿和出差申请时检查路由，均返回制度咨询。Python 3.12.14 同目录追加 `scripts/setup.py --retrieval`，`python -m evaluation.index_probe` 实测 512 维、6→0 重新编码、私有上传两次重建共 7 块及停用后过滤，结果与 3.11 一致。

- **C07 全部对照完成**　最后一轮本机 Qwen3-0.6B 运行 `--variants V0 V1 V2 V3 --prompt-v3 --tag anchored`，开发和测试各 4 份。测试 V2 类型匹配 17/20、引用 11/15、拒答与冲突 0/5、追问 0/1，引用从第二轮 0/15 恢复但仍低于首轮 12/15。V1–V3 的测试 Recall@3 都为 1.0，未证明重排有收益。Q10 选对高铁编号却说总价算两次。`python -m evaluation.summary --write` 和 `python -m evaluation.audit --release` 核验三轮上下文、排序、条件、分母、32 对报告与 576 条执行明细，详见[自动生成的对照表](experiment_tables.md)与[解读](evaluation.md)。

- **D02 假设与更正**　追测“如果把房价改为每晚480元呢？”“如果有负责人审批记录”“能否改为三晚？”等，4 题里 3 题被误当作草稿更正。提前在任务切换和增量合并之前识别假设，提示需明确提供实际信息，保留原草稿，明确改价仍有效。`pytest backend/tests/test_revisions.py backend/tests/test_inputs.py backend/tests/test_model.py` 53 通过。双端增加假设问法的断言，纳入全量复测。

- **C02 与 T12 最终实测**　`python -m evaluation.probe --boundaries --output runtime/probe-1.json` 的[五轮记录](../evaluation/results/probes/qwen-final.json)为真实 Qwen3-1.7B，耗时 264.25 秒，24 次模型请求中 12 个工具调用均已配对。应用复核后给出深圳 500 元、往返合计一次、东京缺证据。三次咨询保留改价后的草稿，0 工单。`python -m evaluation.reference_probe --output runtime/reference-1.json` 同时启用向量、重排和回答模型，[3 次请求](../evaluation/results/probes/reference.json)未发出指定的上传原文或越权指令，唯一工具为 search_policy，0 草稿 0 工单。已停止两个临时推理服务。

- **C09、D01 开发代理与演示复验**　把 Vite 代理端口改为可选 `COPILOT_PORT`，目标只允许本机。实跑 5173 → 8765 登录、32 个评测摘要、SSE 与一次确认重放。Ctrl+C 退出不再打印堆栈。指定 5173 自代理时明确拒绝。`test:e2e -- isolation.spec.ts p1.spec.ts -g '报销中途|C09'` 双端 4 通过，检查假设不生成版本、明确声明后补报、三轮问答的类型/引用/拒答分母、工作流分母。已更新[对照截图](images/evaluation.png)。

- **D01、D02 再次独立安装**　从候选包解压到含空格与中文的新目录。在本机用 3.11.18 重建虚拟环境和前端，`scripts/verify.py` 截至单测为 Pytest 214 通过、子测试 13 通过，Vitest 14 通过。原工作区另用临时库按 `.venv/bin/python scripts/start.py --demo --port 8765` 启动并验证，不影响已有数据。容器用受信 CA 构建，隔离端口 18994，进程 UID 10001。经真实 HTTP 和 SSE 从空卷到草稿 v4，重启后旧令牌返回 401，重新登录、重放确认仍为同一工单。只读检查 1 张工单、1 个幂等键、4 版草稿、6 条资料、32 份报告，SQLite 完整性与外键通过。利用本轮构建缓存再次 `docker compose up --build -d --wait`，运行 `scripts/smoke.py --port 18994` 后复查原卷仍为 1 张，已停止测试容器。

- **D02–D05 候选包复核**　上述 3.11 独立安装的完整验证通过。检查 52 条 Playwright 成功记录，桌面与手机模拟分别涵盖全部 30 个场景编号。Vite 开发代理实测 `5173 → 8765`，包含登录、32 份报告、SSE 及一次确认重放。生产构建的 4 个静态文件与工作区逐字节一致。另以新输出目录复跑 B0 和 workflow，逐条核对 32 + 64 条记录及各指标分母。关闭模型和索引时 V0–V3 均返回 `not_run` 和具体原因。检查包内 245 个文件，没有重复路径、私有数据目录、模型、依赖、数据库或真实凭据配置文件，5 张截图无额外元数据。已保留 P0 原包与原工作区运行数据。

## P0 验收存档

**2026-12-27 · G01 已通过，B01–B16 已完成，P0 本地回归通过。** 本轮接续原有代码和部分测试，保留原目录与演示数据。按[已确认规则](business_rules.md)执行均价余分按时间分配、普通凭证齐全后申请、超标缺例外附件转人工复核、其他席别人工判断、实际日期和明确申报范围。

[运行手册](../README.md) · [环境与命令](environment.md) · [验收矩阵与测试索引](acceptance.md) · [按实际代码讲解深圳改价](decisions.md) · [开发计划](development_plan.md)

## 一、本轮交付与结果

**核心复算**　深圳两晚各 650 元，高铁往返共 860 元。已知支出 2160，标准内 1000，超标 300，交通待核 860。只改房价为每晚 480，已知支出 1820，标准内 960，超标 0，交通仍待核 860。补二等座与普通票据声明后标准内 1820。补齐实际行程、入住退房、乘车日期、事由与范围，预览 v4 时数据库仍为零单。本人点击确认后只生成一张待审核工单。工单仅用于本地演示。

首次安装后执行 [scripts/verify.py](../scripts/verify.py)。Windows PowerShell 用 `py -3.11 scripts/verify.py`，macOS / Linux 用 `python3.11 scripts/verify.py`。下表记录带中文和空格的独立目录中，按手册使用全新依赖和空库复验的结果。全部通过，0 失败、0 跳过。各轮通过数不累加。

| 检查 | 结果 | 验证范围 |
| --- | --- | --- |
| 依赖与代码 | 通过 | Python 3.11.18、SQLite 3.53.1、Asia/Shanghai、Node 24.24.0、npm 11.21.3。pip check、Ruff 通过 |
| [契约](api.md)及前端类型 | 通过 | OpenAPI 3.1 共 25 个设计操作，19 个 P0 实际操作。5 个 JSON、5 个 SSE 示例有效，12 个反例均拒绝。生成类型与规范同步 |
| Pytest | 145 项及 13 个子测试通过 | 包括根目录已有 21 项。另有真实文件库、双连接同步确认、回滚、权限、重启、日期与新反例 |
| Vitest 和构建 | 14 项通过 | 包括非法事件、中文跨字节和终态校验。Vue 严格类型检查和 Vite 生产构建通过 |
| Playwright | 30 项通过，桌面和窄屏各 15 项 | Chromium 156。T23 自动操作桌面 4.96 秒、窄屏 6.53 秒。另查 320、375、390、768、1024、1440 像素的表格和表单 |
| 正式入口 | 通过 | 空库从 `scripts/start.py` 启动，登录开关、静态资源、改价与本人确认、重启重新登录、同键返回原号、SQLite 完整性和外键校验 |

**证据边界**　[矩阵](acceptance.md)中 28 个场景有 P0 断言。T12、T15 只覆盖本地资料和权限。T16、T19 及上传管理、真实模型、向量、重排、评测、容器、云端 CI 均属后续阶段。本轮运行在 Linux x86_64。首次安装需要网络或缓存，离线验收通过浏览器同源限制与测试服务外联拦截完成。没有关闭宿主机网络，未在 Windows、macOS、实体手机或其他浏览器引擎重跑，未测真人阅读时长。应用只使用本地规则、BM25 与模拟资料，未发布或推送。

## 二、B01–B16 交付索引

| 任务 | 实现与查证入口 | 验收要点 |
| --- | --- | --- |
| B01 | [安装脚本](../scripts/setup.py) · [环境](environment.md) · [配置](../.env.example) | 干净安装，兼容通过软链接启动的解释器，锁定依赖并验证时区与 SQLite |
| B02 | [应用](../backend/app/main.py) · [契约测试](../backend/tests/test_contract.py) | 登录开关、统一错误、请求 ID、实际模式和 API |
| B03 | [数据库](../backend/app/models/database.py) · [迁移与种子测试](../backend/tests/test_foundation.py) | 15 张业务表、重复启动、外键与隔离 |
| B04 | [导入与分块](../backend/app/rag/catalog.py) · [模拟制度](../knowledge/policies.json) | 内容哈希、版本、元数据、Markdown 标题与表头 |
| B05 | [金额函数](../backend/app/skills/amounts.py) · [技能测试](../backend/tests/test_skills.py) | 整数分、逐晚上限、未拆分总额、分币守恒和人工判断 |
| B06 | [检索与规则](../backend/app/rag/search.py) · [政策测试](../backend/tests/test_policy.py) | 权限与日期过滤、BM25、引用原文、缺证据与冲突 |
| B07 | [运行服务](../backend/app/services/runs.py) · [流和恢复测试](../backend/tests/test_stream.py) | 请求去重、持久化、断流、停止与进程恢复 |
| B08 | [客户端](../frontend/src/api/client.ts) · [解码测试](../frontend/src/api/stream.test.ts) | 类型化 HTTP、分帧、续读和异常终态 |
| B09 | [知识页](../frontend/src/components/Knowledge.vue) · [咨询与主流程](../frontend/e2e/journey.spec.ts) | 查询日期、切换版本、定位原文、东京拒答 |
| B10 | [抽取](../backend/app/agents/extract.py) · [日期](../backend/app/agents/dates.py) · [工作流](../backend/app/workflows/dialog.py) | 五类意图、字段增量、更正、回退、另开任务和白名单 |
| B11 | [预审](../backend/app/skills/review.py) · [报告与材料](../backend/app/skills/report.py) · [草稿](../backend/app/services/drafts.py) | 两类申请、缺项、版本失效、重算、取消和复核 |
| B12 | [确认事务](../backend/app/services/tickets.py) · [并发测试](../backend/tests/test_tickets.py) | 本人确认、版本及快照校验、唯一性与回滚 |
| B13 | [工作台状态](../frontend/src/stores/workspace.ts) · [逐晚明细](../frontend/src/components/FeeTable.vue) · [表单测试](../frontend/e2e/drafts.spec.ts) | 差量保存、逐晚查看依据、刷新、草稿与工单快照 |
| B14 | [请求边界](../backend/app/middleware/requests.py) · [授权测试](../backend/tests/test_boundaries.py) · [身份切换](../frontend/e2e/isolation.spec.ts) | 反馈归属、私有数据、纯文本呈现、日志、CORS 和限额 |
| B15 | [浏览器夹具](../frontend/e2e/fixture.ts) · [恢复](../frontend/e2e/recovery.spec.ts) · [布局](../frontend/e2e/layout.spec.ts) | 独立空库、真实进程、离线浏览器、改价冲突和响应丢失 |
| B16 | [完整回归](../scripts/verify.py) · [复现手册](../README.md) | 从源码副本安装、回归、静态服务与实际数据库复查 |

## 三、阶段 B 实施过程

以下记录保留各轮问题和当时的下一步。最终状态以本页第一节为准。

### 原工作副本的实施日志 · 2026-12-27

- B01 开始前核对了原件与工作区，未初始化 Git，根目录 21 个既有测试通过。先验证 Python 3.11、Node 24 和本地演示配置，再实现 T01–T10 的规则和检索、T13–T15 的确认与隔离。完整范围为开发计划 B01–B16。

- **B01** 建立 `.venv`、Python 依赖锁、Vue/Vite 工程、npm 锁和 `.env.example`。运行 `pip check` 与上海时区加载成功，`py -3.11 scripts/frontend.py run api:types` 从同一 OpenAPI 生成前端类型。修复 npm.cmd 使用全局 Node 的问题，实际 Vite 8.4.6 运行于本地 Node 24.24.0。首轮用本地 Chrome / Edge 验证，完整安装和构建在 B16 复查。
- **B02–B03 起步** 在临时 SQLite 文件库连续执行 Alembic upgrade 两次，得到 15 张业务表与版本表。下步验证登录、健康检查、请求限制和种子重入。
- **B02–B04** `pytest backend/tests` 首批 3 项通过，覆盖请求体、来源、身份开关、升级降级、重复初始化、哈希拒绝、Markdown 表头与分块。T01 接口初测命中 v2.1。B05 将金额运算移至 `backend/app/skills/amounts.py`，21 项阶段 A 回归仍通过。B10 抽取抽查发现“酒店改成”被误当城市，已收紧匹配，待 T25 集成复测。
- **B05–B06 / B10 局部验证** 已用真实抽取、逐晚计算和可见条款运行深圳四轮输入。T25 仅改房价仍保留深圳、2 晚和 860 元待核。T05 补二等座与票据后预计 1820 元。补充实际行程、事由与范围后才能预览普通申请。下一步接入会话事务、SSE 和草稿控制。
- **B07 / B10–B12 接口联调** 测试客户端在独立空库发出 5 轮消息，SSE 正常结束。实际草稿 4 个版本，第一次确认 201，原键重放 200，编号一致，列表只一条。并发和异常测试仍待执行。下一项 B08、B09、B13 对接真实 UI。
- **B08–B09、B13 进行中** Vue 工作台已对接会话、引用、费用明细、草稿、工单和反馈。运行 `py -3.11 scripts/frontend.py test` 通过 7 个流解析测试，`run typecheck` 首次检查通过。前端增加跨制度均价确认字段后已重新生成类型。下一项浏览器与权限验证。
- **B02 / B06 / B08–B09** 生产构建通过，Chrome 实测 1440×900、390×844 和 375×667 首页。修正 BM25 正常返回多余空降级字段，`pytest backend/tests/test_contract.py` 2 项通过，核对 19 个 P0 路由与成功响应、错误结构、流事件。`pytest backend/tests/test_policy.py` 11 项通过，含 T01–T03、T10、T18 和上海时区跨日。下一项对话、事务与断流测试。
- **B05 / B10–B12** 对话首轮 15 通过、1 失败。T27 发现明确无交通在汇总中丢成未知，已让零费用保留 `0.00 / none`，复测 16 项通过。工单接口初轮 7 项全通过，含两条独立 SQLite 连接同步起跑（201 / 200、仅一单），旧版 409，注入写键失败时整笔回滚、预览后制度变化拒绝写单。按已安装 Starlette 的依赖声明改用 httpx2 测试客户端消除弃用警告。

### 续开发记录 · 2026-12-27

- **B01 环境复核**　收到的工作副本已包含后端、Vue 工作台、依赖锁及 B14 的部分测试，没有 Git 元数据。原 ZIP 全量 CRC 校验通过。保留原有源码，在 Linux x86_64 独立安装 Python 3.11.18、Node 24.24.0（按 `.node-version` 核对官方校验和）及 npm 11.21.3，不复用 Windows 的虚拟环境和依赖目录。`python3.11 -B -m unittest discover -s tests -v` 通过 21 项。首次经外层软链接创建虚拟环境时，复制出的解释器找不到标准库。改从解释器真实安装目录启动，重试 `python3.11 scripts/setup.py`。
- **本轮验收顺序**　先复跑 B02–B12 的后端与契约检查，再用 T01、T02、T04→T25→T05→T21、T10 核对 B09/B13 的真实页面。B14 关注 T12、T14、T15、T29 以及反馈和日志。B15 补桌面、窄屏、重启和断流 T20/T23/T24。B16 使用无业务数据的副本复测全部 P0，记录真实结果和未运行边界。
- **B01–B12 基线**　修复 `scripts/setup.py` 通过软链接创建环境的问题，改为解析启动器真实路径并调用标准库 venv。在独立副本按原启动器重试成功，`pip check`、SQLite 3.53.1 的 STRICT / JSON 探针、Asia/Shanghai、`npm ci`、类型检查和 Vite 8.4.6 构建通过。`.venv/bin/python -m pytest -q -ra backend/tests tests` 通过 72 项和 13 个子测试（已含根目录 21 项）。`tests/verify_contract.py` 通过 25 个设计操作、5 个 JSON、5 个 SSE 示例及 12 个反例，19 个 P0 操作有实际路由测试。`scripts/frontend.py test` 通过 7 项，`run api:types` 重生成结果与原件一致。
- **B05/B06/B10/B11 新反例**　`pytest -q backend/tests/test_policy.py backend/tests/test_revisions.py` 首次 17 通过、12 失败。复现知识页未识别文本内的日期、境外住宿问题返回通用资料、未说明范围却取得预览资格、从零新增车费后沿用旧票据声明、否定语句未撤销声明以及逐晚更正解析问题。先修复并逐项回归，暂不签收。

- **B05/B06/B10/B11 回归**　对齐知识页和聊天的日期、城市、适用范围与拒答。补充改价、撤回声明与新增收费项目的处理，明确申报范围后才可确认。`pytest -q backend/tests/test_policy.py backend/tests/test_revisions.py backend/tests/test_dialog.py backend/tests/test_boundaries.py` 全部 51 项通过。T03 逐晚依据、T17 版本失效和表单字段差量仍需浏览器验证。
- **B13/B15 首轮浏览器**　新增独立空库、固定上海时钟、禁止外联的真实服务夹具。`scripts/frontend.py run test:e2e` 首轮 2 通过、2 失败。T02/T09/T10 知识页通过。T23 桌面与窄屏在提交前均为 0 单，提交后均为 v4 的 1 单，刷新列表却回到了对话页。按身份分别保存标签页的当前页面，继续验证列表、跨期明细、重启与中断恢复。

- **B15 恢复与防重**　重建前端后主流程和知识页 4 项通过，T23 首次成功的自动操作耗时桌面 4.82 秒、窄屏 5.11 秒，不含安装、测试服务启动，不代表真人耗时。`scripts/frontend.py run test:e2e -- recovery.spec.ts` 两种尺寸共 8 项通过。T20 更换服务进程后沿用文件库、端口和原草稿。T24 截断中文字符后从最后完整序号恢复，事件连续，1 次运行、1 个 done。T17 独立连接改价，原预览返回 409 并可重开。T28 首次 201 后丢弃响应，重试 200 同号，库内 1 单、1 个键。
- **下轮覆盖**　用 T03 验证逐晚链接与工单快照，T09/T22 验证表单拒绝非法价格、晚数和例外复核，T11/T30 验证预算与取消，T27 验证新增费用是否要求重新声明。再核查 T12/T14/T15/T29 在浏览器中的用户隔离与反馈。

- **B13/B14 表单与隔离**　`drafts.spec.ts` 桌面首轮 4 项失败。增加按条款和日期定位的逐晚链接、小屏分行核对、关闭详情前等待保存、退出编辑清除错误和差量 PATCH。复跑两种尺寸 6 通过、2 失败，T27 发现“没有交通费用”已有乘车日期。`isolation.spec.ts` 两种尺寸 4 项通过，核对纯文本、反馈归属、身份隔离和另开任务。
- **B10/B11 日期回归**　`pytest -q backend/tests/test_dates.py` 首轮 1 通过、6 失败。T03/T09/T17/T21/T22/T27 涉及入住与行程不等、往返总价误作乘车日、单独调整车次误改行程。按 BR04 分开抽取三组日期。已有 T22、T26 正向夹具仅给入住区间，改为先验证金额及缺项，再由用户明确两段区间相同时验证确认资格。

- **B10/B11/B13 日期与表单复测**　`pytest -q backend/tests/test_dates.py backend/tests/test_tickets.py backend/tests/test_dialog.py backend/tests/test_policy.py backend/tests/test_revisions.py` 第一次 56 通过、3 失败。定位到“行程与住宿日期相同”把“行程与”误识别为城市，修正后 59 通过。`scripts/frontend.py run test:e2e -- drafts.spec.ts` 桌面和窄屏合计 8 项通过。T03 逐晚按条款和日期打开，T27 不再自动附上旧声明或虚构车次日期。
- **补充验收范围**　B05/B10/B11 继续核对 T06/T07/T09/T17/T26/T27/T29 的分币、格式切换、模糊更正和声明有效性。B07/B08 验证 T20/T24 的取消、恢复与不完整帧，B12/B14 核查 T13/T15/T28 的严格请求类型和工单保护。

- **B05/B10/B11/B14 边界复测**　`pytest -q backend/tests/test_revisions.py backend/tests/test_skills.py` 新测试初轮 22 通过、13 失败。修复负数、布尔值、分数晚数、未知实付值的纯函数校验，防止未展示的跨版本分配被确认。表单切换计价必须同时清除旧值，聊天询问票据不自动作声明，“帮我提交”无字段变更时保留预览。收紧重算与可选反馈、检索字段的输入。扩大到 `test_{revisions,skills,dates,dialog,policy,tickets,contract}.py` 85 项通过。下一步对照架构中的独立技能输入输出做 T04/T10/T11/T15/T18/T22 测试，并核对界面说明。

- **B10/B11 技能拆分**　先补合规、材料与报告 3 个独立测试，初次因模块未建立而失败。在 `backend/app/skills/report.py` 提取 `check_compliance`、`check_materials`、`generate_report`，加入具体输入类型。`pytest -q backend/tests/test_{skills,dialog,tickets,contract,revisions}.py` 63 项通过。补 `ExtractionInput`、`TicketQuery` 及权限测试，`test_{skills,boundaries,tickets,stream}.py` 40 项通过。下一轮按 B13/B15 核对 T23 从 320 至 1440 像素的明细和编辑表单，B10 核对 T02/T04/T07/T10/T27/T29 的多日期、两段票价与多意图输入。

- **B10 与 B15 复测**　`test_inputs.py` 首轮 5 项失败。修复带出发城市的报销意图与口语更正，遇到多日期、多目的地和多段车费先澄清，扩大到 5 个文件共 65 项通过。`layout.spec.ts` 首次两项通过，覆盖宽度 320、375、390、768、1024、1440。点击停止的首轮真实运行正确标为 cancelled，但草稿卡片未显示冻结。补中断提示，长回答改从结论开始读，复测布局与取消 4 项、后端 `test_stream.py` 6 项均通过。
- **B16 开始**　新增 `scripts/verify.py` 和 README 启动手册。用 `TZ=America/Los_Angeles python3.11 scripts/verify.py` 复跑，先通过 Pytest 131 项、13 个子测试、7 项 Vitest、契约与构建。继续浏览器全量和源码包干净副本验证，固定时钟仅在测试中使用。

- **B16 全量回归**　Linux 上以宿主时区 `America/Los_Angeles` 运行 `python3.11 scripts/verify.py`。Pytest 131 项及 13 个子测试、Vitest 7 项、Playwright 两种尺寸各 14 项全部通过，未跳过。T23 从开始自动操作到结束，桌面 4.89 秒、窄屏 4.73 秒，不计服务启动和真人阅读。浏览器运行时仅允许同源请求，测试后端拒绝非回环连接。
- **B16 空库复现**　从排除数据库、依赖和构建产物的源码包解压，新建环境执行 `python3.11 scripts/setup.py`，再使用 `scripts/start.py --port 8765`。默认未启用演示时登录为 404。加 `--demo` 后验证 T01→T04→T25→T05→T21，v4 确认前 0 单，确认后仅 1 单，快照 1820 元。停服重启，旧令牌 401，重新登录后同键重试 200 同号，T10 返回缺证据。SQLite 完整性 ok、外键无错误。

- **B08/B13/B15 补查**　按 T17 检查另一窗口先改动尚不可确认的草稿后，本窗口保存冲突是否能直接取回新版本。按 T24 检查非法事件名、标识、消息类型和非终态 done 是否会推进浏览器游标。

- **B08/B13/B15 补查结果**　前端流解析新增反例后首轮 8 通过、6 失败。补事件类型、序号、运行标识和终态校验，`scripts/frontend.py test` 14 项通过。T17 编辑冲突首轮缺少直接重新预览入口。保留表单中未保存的输入，明确选择放弃修改后才取回最新版本。重新构建并运行 `scripts/frontend.py run test:e2e -- recovery.spec.ts`，桌面与窄屏各 6 项通过。用脱敏后的实际改价事件更新接口示例，`tests/verify_contract.py` 仍通过全部样例与反例。

- **B10/B11 交接前复核**　按 T03/T09/T21/T27/T29 核实行程与住宿日期的否定、疑问、无车费时的暂估字段以及多目的地预审，按 T11 检查追问出发地时的简短回答，按 T07/T26 检查询问均价是否误触发分摊。

- **B10/B11 交接前复测**　`pytest -q backend/tests/test_{dates,inputs}.py` 首轮 12 通过、12 失败。收紧日期复用、均价和出发地的判断。否定同日入住会冻结原确认，疑问句不能确认分摊。无交通费不写暂估乘车日，多目的地先澄清，补出发地时保留目的地。加入 `test_revisions.py`、`test_dialog.py`、`test_tickets.py` 一起复测，66 项全部通过。

- **B16 交付回归**　`TZ=America/Los_Angeles python3.11 scripts/verify.py` 全流程通过，0 失败，0 跳过。Pytest 143 项和 13 个子测试、Vitest 14 项、Playwright 30 项。T23 桌面 5.37 秒、窄屏 6.01 秒。单跑 `python3.11 -B -m unittest discover -s tests -v` 的 21 项也都通过，已计入 Pytest。核对 14 份说明的 218 处相对链接、44 个任务及评审节点、30 个场景与归属。`tests/rules_reference.py` 仅移除过期的 Ruff 忽略注释，语法树与原件一致。

- **B05/B16 补充复算**　新增 [test_invariants.py](../backend/tests/test_invariants.py)，以固定种子核对 T01、T02、T03、T06、T07、T22、T26、T27。`python -m pytest -q backend/tests/test_invariants.py` 2 项通过，包含 10,000 组分币、待核与守恒检查和 1,920 组四城跨期、席别、凭证及路由检查。

- **B16 独立安装与截图**　普通目录从源码包新建虚拟环境，`TZ=UTC python3.11 scripts/verify.py` 测试通过。未计新增组合检查时 Pytest 143 项和 13 个子测试、Vitest 14 项、Playwright 30 项。正式入口验证关闭登录、同一身份重启续用和幂等重放，完整性与外键正常。检查文档截图时发现缩放后指针悬停提示遮挡输入框，截图前移开指针并等待提示消失，`layout.spec.ts` 两项与类型检查通过。另在带中文和空格的目录从更新的源包安装，Pytest 145 项和 13 个子测试、Vitest 14 项通过。

- **B16 交付副本完成**　带中文和空格的目录从空库按 `python3.11 scripts/setup.py` → `TZ=UTC python3.11 scripts/verify.py` → `python3.11 scripts/start.py --demo --port 8765` 复验。最终 Pytest 145 项及 13 个子测试、Vitest 14 项、Playwright 30 项全过，未跳过。T23 桌面 4.96 秒、窄屏 6.53 秒，仅计浏览器自动操作。生产构建与工作区逐字节相同。登录开关、v4 确认、重启失效令牌和同键返回原单再次通过。SQLite 外键无错误，完整性 ok。技术决策中的 3 组定向命令分别通过 1、33、4 项，均已计入全量结果。
- **交接**　14 份说明共 220 处相对链接通过检查。交付 ZIP 包含 115 个文件，保留源码、锁文件、模拟制度、配置模板和实测截图。排除本机依赖、构建产物、运行库、缓存与日志。前后端应用代码与复验副本一致，之后仅更新说明、截图及截图前移开指针的测试步骤，截图测试和类型检查已单独复跑。原有本机运行文件与输入副本逐字节一致。未初始化 Git、指定许可证或推送。

## 四、阶段 A 历史记录

### 设计交付

| 日期 | 任务 | 交付与证据 |
| --- | --- | --- |
| 2026-12-27 | A01 | 读完[任务书](../Enterprise-Copilot-Codex.md)全部 426 行。初始仅该文件，无 Git 仓库或分支。[环境报告](environment.md)记录工具、缺项与临时验证 |
| 2026-12-27 | A02 | [协作规则](../AGENTS.md)、[忽略清单](../.gitignore)、本进度文件。未在项目建仓、指定许可证或推送 |
| 2026-12-27 | A03 | [产品需求](PRD.md)明确用户、五类意图、两类申请、三分钟目标与异常行为 |
| 2026-12-27 | A04–A05 | [业务规则](business_rules.md)、[6 条模拟资料](../knowledge/policies.json)、[纯函数](../tests/rules_reference.py)、[规则测试](../tests/test_rules.py)。先写预期，再提供验证用参考计算 |
| 2026-12-27 | A06 | [架构与执行图](architecture.md)、[决策和学习路径](decisions.md)，明确模型、工具、流程、权限与故障恢复 |
| 2026-12-27 | A07 | [数据库设计](database.md)、[SQLite DDL](schema.sql)和[约束反例](../tests/test_schema.py)。设计包含 15 张首版表与 2 张后续表 |
| 2026-12-27 | A08 | [API 说明](api.md)、[OpenAPI](openapi.yaml)、[契约校验脚本](../tests/verify_contract.py)。25 个操作覆盖任务书全部 19 项，另补登录、草稿列表、取消草稿、运行列表、停止和技能目录 |
| 2026-12-27 | A09–A10 | [开发计划](development_plan.md)含 43 项任务和 1 个评审节点，[验收矩阵](acceptance.md)覆盖 T01–T30，完成[评测设计](evaluation.md)、[README](../README.md)和文档交叉检查 |

### 当时的验证结果

以下仅反映阶段 A 结束时的 Windows 11 x64 记录。重复使用不同解释器或测试框架时，以下数量不相加。

| 检查 | 实测结果 | 证据边界 |
| --- | --- | --- |
| 标准库 unittest | Python 3.11.9、3.12.6、3.13.3 各 21 项通过，0 失败，0 跳过 | 16 项规则与资料校验，5 项 SQLite 设计测试。原始时钟样例使用 +08:00 |
| Pytest 9.2.0 | 临时 Python 3.11 环境同组 21 项通过，另有 13 个子断言组 | 不代表已测试前后端 |
| 规则复算 | 跨期 960 / 930 / 30，四城八个限额通过。原题支出 2160、超标 300、交通待核 860。只改价后支出 1820、标准内 960，补二等座及票据后标准内 1820 | 输入为结构化参数，未执行文本抽取、用户声明验真或提交 |
| 空库 DDL | 17 张表、14 个显式索引，外键检查无异常，完整性 ok。金额守恒、归属、唯一键、运行防重等反例通过 | 单连接内存库，尚无 Alembic 迁移、双连接并发或重启测试 |
| OpenAPI 3.1 | 22 个路径、25 个操作，规范校验通过。5 个 JSON、5 个 SSE 示例有效，12 个非法样本均拒绝 | 设计校验，不含运行中的 HTTP、授权和流传输 |
| 文档与公开准备 | 5 张 Mermaid 图语法解析通过。85 处相对链接、任务依赖、用例归属、API 清单与表名对应。临时 Git 夹具中 12 个敏感或运行路径均忽略，8 个公开样例路径均保留 | 未在 GitHub 渲染或发布 |
| 干净副本 | 在项目文件副本禁用第三方包后 21 项基础测试通过。新建 venv 按文档仅安装时区和契约校验工具，时区、规范与示例均通过。4 个 Python 文件通过 Ruff 0.17.8 检查与格式复核 | 只覆盖本阶段交付内容 |
| 隔离依赖检查 | 时区修复验证通过。Python 候选 wheel 解析通过。临时 Node 24.24.0 下 Vite 8.4.6 CLI 和 Vue、插件、Element Plus 导入成功 | 未修改全局版本。未做应用安装、构建或跨系统实测 |

**已处理的问题**　初次运行规则测试时参考模块尚不存在，补齐后复测通过。临时校验工具下载超时，重试后成功。检查中修复了 SQLite 空值可能绕过部分金额检查、接口允许无前提的条件金额、空修改与重算混用等问题。Git 忽略规则校验改为直接传路径参数后，结果与预期一致。

#### 阶段 A 的复现命令

根目录执行 `py -3.11 -B -m unittest discover -s tests -v`。macOS / Linux 将 `py -3.11` 换成 `python3.11`。可选校验按[环境报告](environment.md)安装后执行 `.\.venv\Scripts\python.exe -B tests/verify_contract.py`。如另装 Pytest，可运行 `.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests`。临时验证环境不属于仓库。

### 阶段 A 遗留事项的处理

G01 已通过。B01 已加入时区依赖并固定兼容的 Node 版本。阶段 A 未覆盖的真实接口、并发、持久化、构建和浏览器工作已在 B02–B16 补齐。设计阶段所列模型、向量与评测留在 C 阶段，容器、远端 CI 与公开前检查留在 D 阶段。下一阶段由作者另行安排。
