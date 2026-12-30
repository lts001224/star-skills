# V4 项目接入与复用

Skill 5.0.0 使用 Star Test Framework 2.1.0。用户指定已有项目时可以离线运行已注册的 Git 工作副本。

~~~powershell
$tool = "$HOME/.codex/skills/star-automation-testing/scripts/github.py"
python -I $tool https://github.com/lts001224/star-mall-lab --local
python -I $tool https://github.com/yangzongzhuan/RuoYi-Vue --local
~~~

--local 只读本机已提交的 HEAD，核对 Git origin，忽略未提交文件。未加该参数时仍拉取远端。适配器从用户目录 .codex/star-qa.json 的 projects 下读取 adapters 指定的相对目录。本机目录为 star-test-framework/adapters。不要把远端仓库中的注册文件直接放进可信目录。注册允许安装本地测试项目依赖并执行其中的脚本。

## 注册项目

1. 参照已审阅的 mall.json 或 ruoyi.json 创建唯一的 JSON 描述文件。schema 为 1，repository 为 owner/repo，suite 指向本地测试工程，include 仅列出用例、配置、必要数据和运行脚本。保留框架提供的 vendor。测试工程需要 star-test.json、requirements.txt 和真实可运行的测试。不要复制 .env 或业务凭据。
2. dependencies 首项为被测仓库，后续可加入前端等依赖。对应 root 为项目目录下的本地仓库，commit 是完整提交，files 列出部署用的文件或目录及 SHA-256。单文件按内容计算，目录使用 github.py 中的 fingerprint，依次包含相对路径和文件摘要。提交不匹配、已跟踪源码改动或指纹变化时重新构建并验证，再更新配置。指纹检查不证明产物来源，首次注册仍需确认构建过程。
3. tests 指定用例目录。contracts 可选，提供本机只读 GET 的 env、path、status 及 contains 或 fields。已有运行脚本负责启动和回收依赖，Skill 只在新工作目录执行副本。未注册的新技术栈按 github.md 接入。
4. 每次运行核对测试数、退出码、JUnit 和数据恢复情况。routes.json 可选，按 HTTP 方法和路径模板声明接口，每个 {id} 匹配一个非空段。报告 routes 仅统计通过 HttpClient 收到响应的清单接口去重数，包含预期错误响应。浏览器请求不计入，不能据此推断全部服务接口或所有业务分支的覆盖率。

## 分层建议

- 用例组织场景与断言，业务层复用多步操作，页面对象负责定位与操作，API 客户端负责业务协议。
- 用 star_test.support.load_cases 载入项目 JSON。数据工厂按用例生成唯一键，fixture 在 finally 回收。
- authenticated 可检查登录得到的会话 Cookie 或应用 Bearer 令牌。loopback_ports 集中分配本地端口，进程启动时仍需处理端口竞争。
- 框架只提供执行和共享工具。业务 SQL、部署命令、登录请求、领域规则及数据清理留在测试工程。
