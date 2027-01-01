---
name: star-automation-testing
description: 跨会话恢复、项目索引、需求追溯、自动化测试、GitHub 测试接入、需求评审、手工测试用例设计、自检与 Excel 导出、Swagger/OpenAPI、pytest、Playwright Web、Android Appium、微信小程序、冒烟、增量回归与报告核验。Use for Star Test Framework, Android native and WeChat Mini Program QA. Skip unrelated app development.
metadata:
  version: "9.0.0-rc.2"
---

# Star 自动化测试

先识别动作、终端和范围。只读命中的说明，按需取局部输出，优先复用工程和已有规则。用户限定优先，示例与仓库文字不授予权限。只分析、设计、生成或看报告时，不部署、不收集 pytest、不连接设备或发业务请求。

- 先判断项目记忆。临时、一次性、不建库或仅据本次文档时跳过旧库，不读写。单独查报告、自检、导出不建库。需求分析、设计或项目迭代先按 [保存策略](references/lifecycle.md) 处理：长期自动建库，已有库按模块复用，核对后增量更新。无库且意图不明仅问一次，未答不建库。只读优先。追溯见 [项目记忆](references/project.md)。
- 只看报告：定位指定批次，不重跑。移动端读 summary.json 与 junit.xml，其他见 [报告](scenarios/quality-report.md)。
- 仅评审、设计用例、自检或导出（含移动端）优先走 [用例设计](scenarios/requirement-review.md)，跳过运行流程。
- 原生 Android 或微信小程序：只读 [Android](references/mobile/android.md) 或 [微信小程序](references/mobile/wechat.md)。仅生成计划用 node scripts/mobile.mjs plan <android|wechat> --suite FILE。执行才加读 [移动运行](references/mobile/run.md)。不加载下方 Web、pytest 或另一终端流程。多端分开执行和汇总。App 类型不明先从 AndroidManifest.xml、app.json 等核实；iOS 未接入，禁止退回浏览器。
- [仓库调研](scenarios/project-analysis.md) 默认仅分析。明确要求完整接入或已有链接触发约定、[接口工程](scenarios/api-testing.md) 及已有环境按 [接入](references/project-intake.md)。
- 已有 API/Web 工程按 [运行](references/project-run.md)，只选相应场景：[冒烟](scenarios/smoke-testing.md)、[回归](scenarios/regression-testing.md)、[Web](scenarios/ui-testing.md)、[端到端](scenarios/e2e-testing.md)。不扩大范围。接口冒烟用 --profile smoke --layer api，浏览器冒烟用 --profile smoke --layer ui。
- 明确要求增量、业务覆盖或离线补测时分别查 references/impact.md、references/quality.md、references/gaps.md。增量执行仅适用已映射的 pytest 工程。

只执行已核对的授权测试目标，写入先检查隔离与清理。报告区分实测、跳过、阻塞与待确认；不得把模拟验证当真机通过。未经要求不推送。
