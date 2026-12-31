# 移动端执行

在 Skill 根目录用 Node.js 22+。替换终端 android 或 wechat。用例保存在测试工程。先审阅步骤、依赖、授权设备与测试数据，避免生产账号、外发、支付及真实敏感数据。沿用现有账号状态，共享单会话按序执行，分组应可独立开始。无自动数据回滚，需单列清理与复核。

```text
node scripts/mobile.mjs plan android --suite FILE --profile smoke
node scripts/mobile.mjs doctor android --suite FILE --profile smoke
node scripts/mobile.mjs run android --suite FILE --profile smoke --confirmed --output NEW
```

plan 仅校验 JSON 和筛选，doctor 检查依赖和端口，不开测试会话。按 tags 精确匹配，零匹配停止；仅明确要求整套时省略 --profile。NEW 为新目录，父目录需存在。每例 id 唯一，rule 可关联业务编号。步骤 op 为 tap、input（覆盖输入）、exists、text（精确匹配），输入和文本使用 value。最后一步必须为断言。勿把密码或令牌写入用例。失败不重放，剩余用例不执行。

读取 NEW/summary.json、junit.xml。0 通过，1 步骤失败，3 配置或环境阻塞。未启动可能没有报告；环境错误在 XML 中单列。汇报失败用例 ID、步骤序号、会话清理、未测范围。仅断开或删除驱动会话，不代表业务数据恢复。多个终端分别列证据，不推断跨端同步或并入 pytest 通过率。
