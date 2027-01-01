# Star Skills

用于软件测试和质量分析的 Codex 技能库。

[使用手册与提示词](docs/使用手册.md) · [离线 HTML 手册](docs/使用手册.html)（下载后用浏览器打开，可搜索并复制单条提示词）

编辑 `docs/使用手册.md` 后，在仓库根目录执行以下命令。首次生成需安装 Markdown 解析库，日常查阅无需安装依赖。

```sh
python -m pip install markdown-it-py==4.4.0
python tools/build_manual.py
python tools/build_manual.py --check
```

每个场景使用三级标题，归入对应二级标题，并附一个 text 代码块。将 Markdown 和生成的 HTML 一起提交。校验命令在两版不同步时返回非零退出码。

## V9.0 RC2 · 项目记忆自动选择

按[保存策略](skills/star-automation-testing/references/lifecycle.md)区分长期项目、已有项目和临时任务。意图不明确时只问一次。支持按 ID 合并手工设计增量并另存新版本。

## V9.0 RC1 · 项目复用与需求追溯

仍使用一个 `$star-automation-testing`。在测试项目建立本地 `.star/`，按模块恢复摘要和待办，核对输入变更，按 ID 追溯手工设计、pytest 节点及历史记录。见[项目索引说明](skills/star-automation-testing/references/project.md)。基线仅表示已记录的分析范围，业务结论需要复核。

## V8.1 RC1 · 一个入口，按终端加载

继续使用 `$star-automation-testing`。按指定终端选择 [Android](skills/star-automation-testing/references/mobile/android.md) 或 [微信小程序](skills/star-automation-testing/references/mobile/wechat.md)，仅执行时读取[移动运行说明](skills/star-automation-testing/references/mobile/run.md)。Web/API 使用原 Python 流程，移动命令需要 Node.js 22+。驱动不随 Skill 自动安装。

- “针对 Android 设计登录冒烟用例，输出 JSON 和计划，不连设备。”
- “在已授权的微信开发者工具测试项目运行 smoke，给我失败步骤和未执行列表。”

移动端输出独立的 JSON 与 JUnit。当前覆盖单会话基础交互，未接入 iOS、跨端编排或移动端 Git 增量选测。协议模拟验证不替代真实设备验收。

## V8.0 RC1 · 本地候选版

用 `$star-automation-testing` 加项目和目标即可调用。[八个场景与示例](skills/star-automation-testing/SKILL.md) 支持分开分析、设计、生成、执行和汇总。[增量回归](skills/star-automation-testing/references/impact.md) 依据项目维护的规则映射选择测试函数，并核对 JUnit。首次建立映射和业务断言仍需评审。

- “按最近一次提交回归，检查订单等下游模块，给出 P0 证据和剩余风险。” 见[规则知识库和质量评审](skills/star-automation-testing/references/quality.md)。
- “只评审这份下单需求，按 API、UI 和 E2E 列用例，不执行。”
- “商城只跑接口冒烟。” 先检查 `star.py plan <root> --profile smoke --layer api`，匹配 `smoke and api and not ui`。
- “只看指定批次报告，列出未验证的 P0 规则。” 不重跑。

## Star Automation Testing · v5.5.0

[技能说明](skills/star-automation-testing/SKILL.md) · [仓库接入](skills/star-automation-testing/references/github.md) · [业务分析](skills/star-automation-testing/references/knowledge.md) · [本地适配器](skills/star-automation-testing/references/adapters.md)

分析 GitHub 项目技术栈，生成测试工程，在本地运行 pytest，核验 JUnit 和 HTML 报告。支持静态网站检查、HTTP 契约测试、浏览器回归和 Spring 源码分析。附带 Star Test Framework 2.1.0 Python wheel。

## V5.5 新增能力

[文档导入、测试设计与环境接入指南](skills/star-automation-testing/references/intake.md)

- 导入 Swagger 2.0 与 OpenAPI 3.0/3.1 常用结构，分析 Markdown、TXT 和 DOCX 需求。
- 生成边界值、等价类、判定表和可审阅的 GET 用例草稿。
- 使用已有测试环境验证明确选中的只读 GET，支持 Bearer、Basic、Cookie 和 API Key。仅使用已提供的凭据。
- JSON 无额外解析依赖，YAML 需在运行入口的 Python 环境中安装 PyYAML 6.x。

## 安装

准备 Git 和 Python 3.10+。Spring 分析另需 JDK 17+，可通过 STAR_JDK 指定 JDK 根目录。浏览器和数据库依赖按具体项目安装。

~~~powershell
git clone https://github.com/lts001224/star-skills.git
$dest = Join-Path $HOME '.codex/skills/star-automation-testing'
if (Test-Path $dest) { throw '已安装，请先备份并核对本地版本' }
New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
Copy-Item -Recurse ./star-skills/skills/star-automation-testing $dest
~~~

在 Codex 新会话中使用以下提示，将示例地址换成有权测试的仓库。

~~~text
使用 $star-automation-testing 分析 https://github.com/owner/repo 并在本地生成和执行测试，输出测试报告。
~~~

只分析时也可以在同一 PowerShell 会话执行以下命令。

~~~powershell
python -I "$dest/scripts/github.py" https://github.com/owner/repo --analyze
~~~

## 使用范围

- 默认输出到用户目录 StarQA/Star-Runs，可用 --output 指定目录。
- 遇到 needs_adapter 时由 Codex 继续审阅、编写适配配置并恢复执行。仓库不包含业务项目、部署产物或本机注册配置。使用 --local 需另行注册。
- 接口调用统计只涵盖框架 HTTP 客户端。业务规则需结合需求复核，候选分支不能直接当作漏测缺陷。
- 仅在授权环境运行。安装依赖和执行测试可能运行第三方代码，请先审阅。虚拟环境不提供安全沙箱。
