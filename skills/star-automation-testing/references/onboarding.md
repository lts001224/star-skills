# 新项目接入

## 空目录试用

在获得创建项目的授权后，用随技能提供的脚本生成独立示例。脚本只接受新目录或空目录，不安装全局依赖。

~~~text
python -I <tool> init <new-root>
cd <new-root>
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
python -I <tool> run . --profile full
~~~

macOS 和 Linux 使用 .venv/bin/python。已有 uv 可用 uv venv --python 3.10 与 uv pip install -r requirements.txt。示例只启动本机回环 HTTP 服务，验证正常 JSON 与 404 两种响应。它不证明用户的业务系统已通过测试。

## 接入已有项目

保留现有测试入口。先核对 Python 版本和依赖冲突。无需改动业务后端即可使用 assets 内的框架 wheel。已有项目固定版本优先，在项目虚拟环境内安装；按需使用 mysql、browser、html、reports 可选依赖。Playwright 需要已安装的浏览器。没有浏览器时只执行用户允许的范围，说明未覆盖项。

按项目实际需要创建根目录 star-test.json，避免声明不存在的分组。示例：

~~~json
{"schema_version":1,"project":"catalog","runner":"pytest","isolation":"ephemeral","profiles":{"full":["-q"]}}
~~~

每个身份独享一个 star_test.HttpClient(HttpSettings(url))。使用 expect_json(response, status=200, fields={"id":int}) 检查传输层与字段类型，业务层单独核对状态、金额和副作用。MySQL 默认禁写。只为独立测试数据启用写事务，按本次生成的主键清理；业务脚本可通过 star_test.runner.run_suite(args, root=..., env=..., verify=...) 传入运行后校验回调，回调异常即失败。浏览器用 launch_browser 和 isolated_page 隔离上下文。预期失败时核对响应和持久化状态，避免把任意错误当成成功。

商业项目首次接入先完成一条可重复运行的主流程和异常用例，再扩展覆盖。除非用户要求，不更换已有技术栈或改动 CI 发布策略。
