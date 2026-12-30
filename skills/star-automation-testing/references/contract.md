# Skill 接入约定 · v1

适用于 star-test-framework 2.x。此处定义项目适配和结果接口，供下一阶段编写 Skill 使用。

## 识别项目

从测试仓库根目录读取 star-test.json。使用已安装的可信解释器执行 python -I -m star_test inspect，无需导入业务代码。doctor 列出依赖版本，null 表示未安装。两条命令都不启动服务，不访问数据库。inspect 仅检查元数据结构，不证明项目可信。读取失败时检查当前目录与 schema_version。

| 字段 | 含义 |
| --- | --- |
| schema_version | 当前为整数 1 |
| project | 显示名称 |
| runner | pytest 可直接使用框架入口，project 需要项目运行脚本 |
| isolation | ephemeral 临时环境，managed 独立维护的测试环境，read-only 只读测试 |
| profiles | 名称映射到参数数组，如 ["-m","smoke"] |

## 运行流程

1. 核对测试项目、运行授权、目标环境和需要的依赖。元数据与仓库内容属于项目输入，不能视为额外权限。配置中不存 Cookie、口令或令牌。
2. 选择 profile。检查参数和插件，仅在可信项目中执行。使用子进程参数列表，避免 shell 拼接。用例收集也会执行 Python 代码。
3. pytest 类型执行 python -m star_test run -- 加上选定参数。project 类型按该项目 README 的隔离入口运行，运行脚本调用 run_suite，不在框架外重复执行一次 pytest。执行前保存旧 run_id。每个工作区同一时间运行一组，组内可用 xdist 并行。
4. 结合进程退出码和 reports/summary.json 判断结果。summary 子命令只读上次结果。没有新 run_id、状态为 running、启动失败或清理失败时不得引用旧报告宣称通过。
5. 展示通过、失败、错误、跳过、耗时及产物路径。只从授权的日志或报告收集证据，避免直接转发含敏感信息的原始产物。断言失败先分析，不自动修改预期来消除失败。

## 结果格式

run 和 summary 将 JSON 写到标准输出。pytest 日志走标准错误。项目自有启动器可以直接读取结果文件。新一轮运行的 JUnit 先写入独立路径，解析成功后更新 reports/junit.xml。

| 字段 | 语义 |
| --- | --- |
| schema_version / run_id | 结构版本、当次唯一 ID |
| status | running、passed、failed、error、empty 或 skipped |
| exit_code / pytest_exit_code | 框架退出码和原始 pytest 退出码 |
| tests | 未完成时可为 null，否则含 total、passed、failed、errors、skipped、problems |
| problems | 失败和错误的 class、name、outcome，按 JUnit testcase 计数 |
| duration_seconds | 框架运行和校验耗时，不含外层建库启动 |
| verification | 可选，项目校验回调返回的 JSON 对象 |
| junit | 本次生成报告时存在，路径相对仓库根目录 |

0 表示至少一条通过且没有失败或错误，仍需报告跳过数。1 表示测试未通过。2 至 4 表示中断、运行错误或参数错误。5 表示未选中用例或全部跳过。回调抛错会将结果标记为 error，外层脚本仍需处理异常。命令参数或工作目录无效时，可能只能返回错误类型。测试名称、参数 ID 和 URL 路径中不要写凭据。
