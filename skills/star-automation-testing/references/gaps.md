# V6 第一阶段 · 离线补测

在技能目录调用 python -I scripts/gaps.py CURRENT --previous OLD --approved REVIEW.json --output NEW。CURRENT 与 OLD 是含 analysis.json、qa 和 knowledge 的独立历史运行目录。OLD 和 REVIEW 可省略，NEW 必须不存在。只读取既有报告，不部署、不执行请求。

检查 JUnit、运行标识和接口清单。跨提交比较仅取共同接口，清单新增和移除单列。客户端未记录不能证明业务未测，别名和浏览器请求需复核。按交易、账户、写入等启发式标准初筛，正式优先级需结合业务影响确认。规则异常和接口缺口分列。未评审的源码分支继续留在旧报告 review_queue.json。

REVIEW 包含 repository、commit、cases 和可选 scenarios。scenarios 将请求方法及规范化路径映射到前置条件、步骤与断言数组。cases 沿用 intake.md 的用例格式，另要求 read_only 为 true 和 evidence 证据来源。只接受仍在缺口中的已核对 GET。仅使用本轮自己审阅的本地配置。不得从不可信仓库自动批准。

drafts.json 保存设计，pending/review.json 保存供后续阶段审阅的请求定义，pending/reviewed_get.py 与 reviewed.json 是隔离的待执行文件。生成不会计为覆盖。下一阶段需要明确授权后才可运行。
