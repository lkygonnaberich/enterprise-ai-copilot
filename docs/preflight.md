# P2 交接与公开前核实

范围为虚构公司、合成场景和仅本地模拟身份。[公开仓库](https://github.com/lkygonnaberich/enterprise-ai-copilot)提供源码与可复核的实验记录。未选择开源许可证。最新的执行次数、错误和重跑结果见[进度](progress.md)。

## 1. 任务书第 13 节逐项核对

| 核对问题 | 验证方式与结果 | 适用范围 |
| --- | --- | --- |
| 新副本能否启动 | 从发布清单生成 ZIP，解压到含中文和空格的空目录，依照 [README](../README.md) 执行 `scripts/setup.py`，用 `scripts/start.py --demo --port 8765` 实际访问首页、静态资源和接口。另用 [Compose](../compose.yaml) 做冷启动和保留卷重启 | 首次安装或镜像构建需网络或缓存。无隐藏 Key、模型下载、向量服务、Redis 或独立数据库要求。受管网络的证书挂载见[环境手册](environment.md) |
| 离线能否完成演示 | [浏览器夹具](../frontend/e2e/fixture.ts)拦截外部请求，[测试后端](../backend/tests/browser_server.py)限制外联。T23 在两种视口完成引用、改价、确认、刷新、范围外拒答。运行记录区分本地、模型、降级和模拟 | 默认 BM25 和模板。评测中心能看历史模型结果，页面另列当前配置。机器本身未做物理断网测试 |
| 换城市、价格、晚数是否复算 | [T26](../frontend/e2e/matrix.spec.ts) 输入武汉三晚，每晚 499.50。实付 1,498.50 元，标准内 1,140.00 元，超标 358.50 元。与深圳共用[逐晚规则](../backend/app/skills/review.py)和[整数分计算](../backend/app/skills/amounts.py) | 限额取对应日期和城市。无可用制度时不按其他城市代算。更多边界见[组合检查](acceptance.md) |
| 日期、冲突和缺项是否分开 | T02、T03 旧版与跨月分别计价。9 月 30 日与 10 月 1 日各 480 元，按 450 与 500 限额得到 930 元。T07 只给总额先问明细，T27 普通凭证缺失不能确认，T22 缺例外附件只到人工复核，T10 境外不套用，T18 重叠条款展示冲突并停止确认 | 冲突只在隔离副本制造，默认制度无冲突。票据为声明，未验真 |
| 结论与金额能否回查 | T01、T03、T19、T21 从回答打开版本、原文和生效区间，从报告查看逐夜实付、上限、标准内与差额。发布前[复核引用](../backend/app/services/runs.py)，[确认事务](../backend/app/services/tickets.py)保存费用、范围、声明与当时的依据 | 用户输入与预算是申报值。独立开放问答实验保留错答、漏引，不能作为计费依据 |
| 过期、重复、越权和异常是否覆盖 | T12、T15、T16、T17、T28、T30 验证恶意资料、身份、超时、错误 JSON、非法工具、旧预览、响应丢失和回滚。T13 同版并发提交只有一个 201，重放 200 同一单号 | [可控故障](../backend/tests/test_model.py)与[真实工具调用](../evaluation/results/probes/qwen-final.json)分开。演示账号不具备企业认证强度，禁止暴露到公网 |
| 刷新与重启后能否接续 | [T20、T24、T28](../frontend/e2e/recovery.spec.ts)验证续读、服务恢复与重复点击。实际 HTTP 重启使旧令牌失效，重新选原身份能找回旧会话和原工单。P0 非空临时库升级后仍可改价、按原键取得原工单 | SQLite 单进程，不提供多机一致性、物理断电或跨端同步保证。先停服务并备份库及伴随目录再升级 |
| 复核能否越权及如何对照 | [六张合成工单](../evaluation/results/probes/review.json)逐项比较同一快照，独立 stdio 验证写入拒绝。编辑期间旧报告不得放行 | 角色工具只读，模型只选择首项。没有观测到额外准确率收益 |
| 两家企业如何迁移 | [真实库验收](../evaluation/results/probes/storage-final.json)验证不同账号、越界拒绝、事务中断、27 表和一份原件往返、缓存损坏与停服。另核验[分库检索](../evaluation/results/probes/tenant-index.json) | 本地身份可切换，单进程，不提供企业 SSO、多实例一致性或生产压测结论 |
| 如何处理收件超时 | [沙箱演练](p2.md)覆盖二次确认、按事件号重试、回执复用、撤回与两窗口提醒。读取通知失败后只补读列表 | 所有收件在本机完成，财务、站内提醒各一通道。未接真实财务、外部消息或第三方审批 |
| 演示、模拟、实测与未验证项是否区分 | [演示稿](demo.md)与[新版截图](compatibility.md)使用生产构建和虚构数据。[评测说明](evaluation.md)区分离线回归、本机模型、模拟故障和待人工核查。自动化检查版本、锁文件、类型、测试与报告 | 交回包附 Linux x86_64 实测。接手后另行复验 Windows 与 Chrome 的桌面、窄屏视口。macOS、实体手机、其他浏览器引擎、第三方托管模型、远端 Actions、真人计时和人工评审未执行 |

## 2. 本地交接

1. 按 [README](../README.md) 启动，打开“智能对话”，先在新会话完成[90 秒演示](demo.md)。端口被占用时改用 `--port 8765`。正常演示不用配置模型。
2. 如果要保留旧数据，先停服务，备份 `runtime/copilot.sqlite3`、同名 WAL / SHM 文件和 `copilot.sqlite3.assets`。如有第二家，备份追加 `.branch.sqlite3` 的整套文件。可选双库还要单独保管组件配置、卷与原件。[升级与往返](environment.md)均在副本上验证。容器数据在独立的命名卷，不与本机目录自动同步。切勿清空旧库来解决迁移错误。
3. 要改业务规则，先读[规则](business_rules.md)，逐条核对涉及的[用例](acceptance.md)。调整受信条款应新增版本，保留旧快照与日期测试。知识库上传只能作为参考。
4. 进入装好依赖的根目录复核。下列命令不会发布任何内容。打包需新文件名，脚本会读回 ZIP 逐项核对。

**Windows PowerShell**

```powershell
py -3.11 scripts/verify.py
py -3.11 scripts/package_source.py --out ..\copilot-review.zip
```

**macOS / Linux**

```sh
python3.11 scripts/verify.py
python3.11 scripts/package_source.py --out ../copilot-review.zip
```

## 3. 获取公开版本与核对提交范围

[打包程序](../scripts/package_source.py)按源码目录、固定配置、演示图片和[成对报告摘要清单](../evaluation/results/reports.sha256)选择文件，检查路径、体积、链接及常见本机标识和凭据模式。请对照[忽略清单](../.gitignore)人工复核新增源文件、图片、任务书、合成样本和评测报告的公开范围。不要提交真实资料、个人记录、路径、密钥、API 响应日志、上传附件、索引、数据库、依赖、权重或构建目录。自动扫描无法判断所有隐私与授权问题。

在一个尚无同名子目录的位置获取源码。以下命令适用于 Windows PowerShell 和 macOS / Linux。

```sh
git clone https://github.com/lkygonnaberich/enterprise-ai-copilot.git
cd enterprise-ai-copilot
git rev-parse HEAD
git status --short --branch
```

按 [README](../README.md) 安装并运行。后续修改时只暂存已审查的文件，在提交前复核差异。

```sh
git diff --cached --stat
git diff --cached --check
git diff --cached
```

发布后在 [GitHub Actions](https://github.com/lkygonnaberich/enterprise-ai-copilot/actions/workflows/ci.yml) 按提交号核对 [离线检查工作流](../.github/workflows/ci.yml) 的 Linux 与 Windows 结果。工作流不需要真实模型密钥。
