# 开发环境与离线复现

请在项目根目录执行以下命令。根目录包含 `scripts`、`backend`、`frontend` 和 `docs`。不要把原电脑的 `.venv`、`node_modules` 或 `runtime` 拷到另一台机器。

## 1. 需要准备什么

| 组件 | 本版要求 | 交回包随附的 Linux x86_64 实测 |
| --- | --- | --- |
| Python | 推荐 3.11，项目允许 3.11、3.12。需要标准库 venv、pip | CPython 3.11.18，另在干净副本用 3.12.14 安装核心和检索两份锁、构建、测试、重启并验证索引复用 |
| SQLite 与时区 | Python 自带 SQLite 需支持 STRICT 和 JSON。依赖锁包含 tzdata | SQLite 3.53.1，Asia/Shanghai 可加载 |
| Node.js 与 npm | 推荐 [`.node-version`](../.node-version) 的 Node 24。用 npm 和唯一 [package-lock.json](../frontend/package-lock.json) | Node 24.24.0、npm 11.21.3、Vite 8.4.6 |
| 浏览器 | 页面可用现代浏览器。自动验收用 Chromium、Chrome 或 Edge | Chromium 156.0.8078.79，Playwright 1.66.1，含窄屏模拟 |
| 数据和网络 | 本地 SQLite 文件、仓库内的 6 条模拟资料。首次安装需网络或已有完整包缓存 | 浏览器测试只允许应用的回环地址，服务端禁止主动连接和域名查询 |

2026-12-28 在 Windows x64 另行验证了 Python 3.11.9、SQLite 3.45.1、Asia/Shanghai、本地 Node 24.24.0、Vite 8.4.6、Playwright 1.66.1 和 Chrome 159。全局 Node 22.11.0 保持原样。直接执行 `npm.cmd --version` 为 11.14.1，项目脚本 `py -3.11 scripts/frontend.py --version` 实际使用 npm 10.9.0。详见[兼容验证](compatibility.md)。

Python 依赖见 [pyproject.toml](../backend/pyproject.toml) 和 [requirements.lock](../backend/requirements.lock)。不需要全局安装 FastAPI、单独安装 SQLite 服务器、浏览器扩展、Docker 或模型权重。

## 2. 安装与启动

**Windows PowerShell**

```powershell
py -3.11 --version
node --version
npm.cmd --version
py -3.11 scripts/setup.py
py -3.11 scripts/start.py --demo
```

**macOS / Linux**

```bash
python3.11 --version
node --version
npm --version
python3.11 scripts/setup.py
python3.11 scripts/start.py --demo
```

首次确认输出有 `Asia/Shanghai`、`No broken requirements found` 和 Vite 构建成功。启动后浏览 [应用首页](http://127.0.0.1:8000)、[健康状态](http://127.0.0.1:8000/api/v1/health) 或 [当前接口契约](http://127.0.0.1:8000/openapi.json)。正常演示的服务和数据库为 `ok`，索引为 `ready`，`actual_mode=demo`，Embedding 与重排为 `disabled`。

- [安装脚本](../scripts/setup.py) 解析当前 Python 的真实路径，创建项目虚拟环境，按锁安装，检查依赖、时区和内存 SQLite，执行 `npm ci` 与 `npm run build`。重复执行会刷新前端依赖与构建产物，保留本机业务库。
- [启动脚本](../scripts/start.py) 使用项目虚拟环境。加 `--demo` 即可，无需复制配置。后端同时提供 API 和本地构建好的网页，单进程只监听 `127.0.0.1`。初始化时自动迁移与装入模拟数据。关闭后只需重跑启动命令。
- 默认端口冲突时追加 `--port 8765`。本轮对交付副本采用备用端口。任何端口都只对当前机器有效。不要使用公网转发、反向代理或多进程 worker 启用演示身份。
- 使用 [DeepSeek 快捷入口](deepseek.md) 时传入 `--deepseek`，默认只在本机 8001 提供模拟身份，另用 `runtime/deepseek.sqlite3`，保持本地 BM25。快捷入口与 `--demo` 互斥。
- 两个快捷选项都未传入且没有显式开启本地身份时，登录返回 404，健康检查仍可用。退出服务用 Ctrl+C。

## 3. 配置与数据隔离

[配置模板](../.env.example) 的所有外部凭据均为空。启动参数 `--demo` 强制开启本机模拟身份和离线模式，关闭对话模型、向量与重排，选择 BM25。数据库等其余设置按当前进程环境、根目录 `.env`、[代码默认值](../backend/app/core.py) 的顺序取值。不要提交 `.env` 或原始数据库。

| 配置项 | 实际作用 |
| --- | --- |
| `APP_MODE` | 不传快捷选项时缺省为 `demo`。`llm` 使用显式配置的兼容服务，配置不完整或执行失败时记录原因并回到本地流程 |
| `DEEPSEEK_API_KEY` | 快捷入口只读取专用密钥，留空时在本机终端隐藏输入。普通入口仅在 `llm` 模式且地址精确匹配官方基础地址时自动读取此项。详见[模型版说明](deepseek.md) |
| `ENABLE_LOCAL_DEMO_AUTH` | 缺省关闭。显式允许后可在普通员工与知识管理员之间切换，不能充当生产认证 |
| `DATABASE_URL` | 缺省 `sqlite:///runtime/copilot.sqlite3`。相对路径从项目根目录解析。可选择另一个不存在的文件演练空库 |
| `BRANCH_DATABASE_URL` | SQLite 模式必须保持空值。PostgreSQL 模式需要两个独立本机数据库及不同账号，推荐使用第 8 节的脚本注入 |
| `COPILOT_REDIS_URL` | 缺省为空。仅接受回环地址的 reports 账号，缓存的只有已验证的历史评测摘要 |
| `REQUEST_TIMEOUT_SECONDS` | 缺省 30 秒，在 1–120 秒内取值。每次对话至多 8 次工具调用 |
| `LLM_*`、`EMBEDDING_BACKEND`、`RERANK_ENABLED` | 默认留空或禁用。三种增强分别配置，依赖、路径和实测命令见[模型复现](models.md) |

**另建空库演示**　停止当前进程后，在新终端选择未用过的文件名。关闭该终端即恢复原环境。无需删库。

```powershell
$env:DATABASE_URL = 'sqlite:///runtime/practice.sqlite3'
py -3.11 scripts/start.py --demo --port 8765
```

```bash
DATABASE_URL=sqlite:///runtime/practice.sqlite3 python3.11 scripts/start.py --demo --port 8765
```

演示账户身份映射固定，浏览器令牌仅保存在内存中，重启后会重新登录。聊天、反馈、事件、版本和快照保留在本机文件库，切换身份不共享业务记录。只能使用模拟信息。

## 4. 开发与验证

开发前端时先启动后端，再在另一终端启动 Vite。访问 [开发页](http://127.0.0.1:5173)，`/api` 由 [Vite 配置](../frontend/vite.config.ts) 代理到本地 8000。若后端采用 `--port 8765`，请在运行 Vite 的终端先执行 `$env:COPILOT_PORT = "8765"`（PowerShell）或 `export COPILOT_PORT=8765`（macOS / Linux）。代理只接受本机端口。修改后端后重启服务，修改前端会在 5173 热更新，重新构建后才会更新后端托管的静态页。

| 操作 | Windows PowerShell | macOS / Linux |
| --- | --- | --- |
| 启动 Vite | `py -3.11 scripts/frontend.py run dev` | `python3.11 scripts/frontend.py run dev` |
| 类型生成（更新契约后） | `py -3.11 scripts/frontend.py run api:types` | `python3.11 scripts/frontend.py run api:types` |
| 检查生成物是否同步 | `py -3.11 scripts/frontend.py run api:types -- --check` | `python3.11 scripts/frontend.py run api:types -- --check` |
| 标准库规则和 DDL | `py -3.11 -B -m unittest discover -s tests -v` | `python3.11 -B -m unittest discover -s tests -v` |
| Python 全部测试 | `.\.venv\Scripts\python.exe -m pytest -q -ra backend/tests tests` | `.venv/bin/python -m pytest -q -ra backend/tests tests` |
| 前端单测 | `py -3.11 scripts/frontend.py test` | `python3.11 scripts/frontend.py test` |
| 类型检查与构建 | `py -3.11 scripts/frontend.py run build` | `python3.11 scripts/frontend.py run build` |
| 真实浏览器（先重建） | `py -3.11 scripts/frontend.py run test:e2e` | `python3.11 scripts/frontend.py run test:e2e` |
| **完整离线验证** | `py -3.11 scripts/verify.py` | `python3.11 scripts/verify.py` |

[完整脚本](../scripts/verify.py) 禁用 pip 包索引和 npm 联网更新，检查依赖、Ruff、OpenAPI、JSON 和 SSE 样例、Pytest、生成类型、Vitest、生产构建与 Playwright。无需提前启动服务。每个浏览器测试自动创建独立 SQLite 库和回环端口。失败快照仅保存在已忽略的 `frontend/test-results`。如需复现文档截图，在本机设置 `COPILOT_E2E_SCREENSHOTS` 为专用目录，运行 `run test:e2e -- layout.spec.ts p1.spec.ts p2.spec.ts`。完整命令见[演示提纲](demo.md)。

## 5. 常见问题

- **找不到 3.11 或缺少 venv**　Windows 用 `py -0p` 核对已安装解释器。Linux 安装与 3.11 对应的 venv 组件。不要在多套 Python 之间复用虚拟环境。若手头有异机环境，先另存，再从干净源码运行安装脚本。
- **提示找不到 Asia/Shanghai 或不支持 STRICT**　用项目解释器重跑 `scripts/setup.py --check-runtime`。检查实际运行的 Python 和锁定的 tzdata。SQLite 取自 Python 驱动，升级独立 CLI 不会改变驱动。
- **Node 版本过低**　使用 Node 24。原 Windows x64 的 22.11.0 低于 Vite 8 对 22 系列的最低版本 22.12。此平台已有 npm 时，安装脚本可在 `.venv/tools` 准备锁定的 Node，无需替换全局版本。浏览器验收使用 Node 内置 `node:sqlite`，建议全程用 24。
- **找不到测试浏览器**　先安装 Chrome、Edge 或 Chromium。非标准安装路径可设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` 指向可执行文件。安装阶段也可在 Windows 运行 `.\frontend\node_modules\.bin\playwright.cmd install chromium`，macOS / Linux 运行 `frontend/node_modules/.bin/playwright install chromium`。自动验收不会下载浏览器。
- **页面打不开或仍是旧版**　确认构建成功，停止并重启后端。生产静态目录仅在启动时检测。Vite 5173 和生产页面 8000 的浏览器存储各自独立，可以从近期会话重新打开同一份业务记录。

## 6. 平台边界

Windows 的新副本在带中文、空格和百分号的目录完成安装及 HTTP 检查。命令行重定向时按 UTF-8 写入安装、验收、打包和冒烟检查的日志，保留用户指定的 `PYTHONIOENCODING`。旧版 PowerShell 读取 UTF-8 文件时可用 `Get-Content -Encoding UTF8`。其他 Python 工具可先在当前窗口设置 `$env:PYTHONUTF8 = "1"`。新版未在 macOS 和实体移动设备上复跑。各轮结果、失败与修复见[进度](progress.md)。

## 7. 容器路径

需要 Docker Engine / Docker Desktop、BuildKit、Compose v2。初次构建会联网取得固定摘要的 Python 和 Node 基础镜像，以及锁文件中的发行包。普通演示镜像仅含核心 Python 依赖、静态前端和可公开的知识与报告。它不读取宿主项目的模型配置。

```sh
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
docker compose logs --tail 30
docker compose stop
```

运行后访问 [127.0.0.1:8000](http://127.0.0.1:8000)。首次构建后用 `docker compose up --no-build -d --wait` 再启动即可。标准命名卷 `demo-data` 保存数据库和上传资料。`stop` 保留卷。新实验建议显式换项目名，例如 `docker compose -p traveltrial up --build -d --wait`。不要同时占用相同端口。使用单独项目时后续命令也带同一 `-p`。

- 在 Windows PowerShell 用 `$env:COPILOT_PORT = "8765"`，在 macOS / Linux 用 `export COPILOT_PORT=8765`。浏览器地址随端口变化。如果 Docker 子网重叠，可以在启动前把 `COPILOT_NET` 设为另一个未使用的私网前三段，例如 `172.29.241`。
- [Compose](../compose.yaml) 只在宿主 127.0.0.1 映射端口。容器内以 UID 10001 运行，根文件系统只读，保留临时目录与数据卷。独立网桥的 .1 地址用于宿主访问，其他私网主机不能登录。禁止将服务转发给公网或扩展为信任整个网段。容器入口另有 Python 出站连接保护。只允许受信任的本机使用。
- 当前验证环境的 HTTPS 代理使用额外 CA。只有遇到这一情况才需要用本机可信的 PEM 证书包，不能关闭证书校验。Linux 本次执行 `export COPILOT_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt` 后运行 `docker compose -f compose.yaml -f compose.ca.yaml build`，接着按上面的 `--no-build` 命令启动。PowerShell 用 `$env:COPILOT_CA_BUNDLE` 指定受信 PEM 的真实路径。该证书由 BuildKit 临时挂载，不写入运行镜像。
- 有 Python 时可对已启动的服务运行 `python3.11 scripts/smoke.py` 或 `py -3.11 scripts/smoke.py`。可追加 `--port 8765`。默认只检查服务和演示登录。追加 `--exercise-empty` 会向空白员工账号写入 1 个会话、4 版草稿、1 张模拟工单、2 次复核、1 次本机模拟投递及撤回、4 份回执和 2 条通知。还会初始化第二家企业并检查隔离。已有业务记录会拒绝这一写入检查。

## 8. P2 升级与可选双库

### 先在副本上升级

默认的 P2 复核、模拟投递和企业切换只需第 2 节。旧 SQLite 文件继续属于海岚科技（`demo`）。青禾制造（`branch`）的文件名在主库名后追加 `.branch.sqlite3`。例如主库为 `practice.sqlite3`，第二家使用 `practice.sqlite3.branch.sqlite3`。不接受两库共用同一文件。此前没有第二家数据时不需要手工建库。

1. 停止旧服务。保留原项目和完整数据备份，涵盖 SQLite 主文件、同名 `-wal`、`-shm` 等伴随文件和每家 `.assets` 目录。备份留在本机受控目录，不放入源码包。容器使用独立卷，先做卷备份。
2. 在新项目完成安装。仅将需要演练的已停服数据副本按原文件名放入新项目的 `runtime`。启动会按顺序执行迁移，正常完成后达到 `0004_sandbox`。打开历史会话、引用、工单、附件和复核页核对，核实另一家无法读取。
3. 旧版程序需要用旧库备份启动。不要把含新记录的库直接降级，降级会丢弃新表。验证期间只使用副本，若有新增业务，恢复旧备份也会丢失这部分变化。演示系统不支持在线搬迁、双写或冲突合并。

### 单独试用 PostgreSQL 17 和 Redis 7.4

本机使用 [组件配置](../compose.services.yaml)和[启动器](../scripts/services.py)启动数据库和缓存，应用仍在本机 Python 中运行。先完成第 2 节安装并启动 Docker。组件与第 7 节的独立应用容器分开使用。数据库和缓存默认仅映射 127.0.0.1 的 15432 与 16379。首次 `up` 可加 `--db-port 25432 --cache-port 26379` 选择不同空闲端口。脚本为两家生成不同的库和账号，连接与项目参数保存在 `runtime/p2-services.json`。此文件含随机口令，应限制为仅本人可读，和数据库卷、`runtime/pg-*.assets` 一起保管。后续 `up` 沿用原配置，`stop` 保留卷。不要粘贴配置或容器环境到日志、仓库或聊天。

**空库体验**　执行下列命令。工作台在 [8765](http://127.0.0.1:8765) 显示当前企业、PostgreSQL 和缓存状态。按 Ctrl+C 退出工作台后再执行最后一行。首次 `start` 会写入初始数据。如果要导入已有 SQLite 数据，应在首次 `up` 后先跳到下一小节，等搬迁完成才能 `start`。

```powershell
py -3.11 scripts/services.py up
py -3.11 scripts/services.py start --port 8765
py -3.11 scripts/services.py stop
```

```sh
python3.11 scripts/services.py up
python3.11 scripts/services.py start --port 8765
python3.11 scripts/services.py stop
```

### 已有数据往返试验

使用另一个干净项目及新卷，先停工作台，仅保留上一步的组件 `up`。每个方向按企业各执行一次，没有第二个源库时跳过第二行。这里只示范默认主库名。命令要在根目录以 `-m` 执行，使用带依赖的虚拟环境解释器。

| 方向 | 首家 | 第二家 |
| --- | --- | --- |
| SQLite 到 PostgreSQL | `runtime/copilot.sqlite3` → travel_demo | `runtime/copilot.sqlite3.branch.sqlite3` → travel_branch |
| PostgreSQL 到新 SQLite | travel_demo → `runtime/recovered.sqlite3` | travel_branch → `runtime/recovered.sqlite3.branch.sqlite3` |

**迁入**　目标需为空库且无旧附件。请勿用已经启动过的测试库覆盖导入。若已试用空库，可在新的源码副本上使用另外两个端口创建独立项目。

```powershell
.\.venv\Scripts\python.exe -m scripts.transfer to-postgres --tenant demo --sqlite runtime/copilot.sqlite3
.\.venv\Scripts\python.exe -m scripts.transfer to-postgres --tenant branch --sqlite runtime/copilot.sqlite3.branch.sqlite3
py -3.11 scripts/services.py start --port 8765
```

```sh
.venv/bin/python -m scripts.transfer to-postgres --tenant demo --sqlite runtime/copilot.sqlite3
.venv/bin/python -m scripts.transfer to-postgres --tenant branch --sqlite runtime/copilot.sqlite3.branch.sqlite3
python3.11 scripts/services.py start --port 8765
```

**迁回**　复核后退出工作台。保持 PostgreSQL 运行，选择未使用过的新文件名。搬迁会验证表、版本、企业和原件，失败时保留原库。应用端重新登录并切换企业复核。新终端不要继承旧的 `BRANCH_DATABASE_URL` 或 `COPILOT_REDIS_URL`，项目 `.env` 中也应留空。

```powershell
.\.venv\Scripts\python.exe -m scripts.transfer to-sqlite --tenant demo --sqlite runtime/recovered.sqlite3
.\.venv\Scripts\python.exe -m scripts.transfer to-sqlite --tenant branch --sqlite runtime/recovered.sqlite3.branch.sqlite3
py -3.11 scripts/services.py stop
$env:DATABASE_URL = 'sqlite:///runtime/recovered.sqlite3'
py -3.11 scripts/start.py --demo --port 8765
```

```sh
.venv/bin/python -m scripts.transfer to-sqlite --tenant demo --sqlite runtime/recovered.sqlite3
.venv/bin/python -m scripts.transfer to-sqlite --tenant branch --sqlite runtime/recovered.sqlite3.branch.sqlite3
python3.11 scripts/services.py stop
DATABASE_URL=sqlite:///runtime/recovered.sqlite3 python3.11 scripts/start.py --demo --port 8765
```

[搬迁实现](../backend/app/models/transfer.py)使用 SQLite 在线备份 API 取得一致副本，在该副本升级，检查活动任务、原件哈希及读回的数据摘要，按单企业事务提交。两家分开核对，任一家失败都先不要切换。若提示提交结果未知，保留现场，先核对目标行数和附件，避免重复覆盖。向量索引按目标模型重建。只想复现一次完整的并发、故障和往返实验，可用[隔离探针](evaluation.md)，它使用自己的临时卷。
