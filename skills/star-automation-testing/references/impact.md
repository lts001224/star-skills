# 变更选测

V8 增加 [跨模块依赖、场景核对与知识快照](quality.md)。关联的下游规则也会被选中；P0 证据不足或存在未关闭缺陷时，执行成功也可能返回 4。

适用于已有 Star 测试工程的两个已提交版本。工作区未提交内容单独说明。先读业务差异、需求和断言，按角色、前置状态、动作、可见结果、持久化与清理拆规则。核对风险等级，不能仅凭文件名建立已验证关系。

## 在测试工程维护 impact-rules.json

若首次接入，由 Codex 根据实际源码和已有测试建立映射。只分析时可在独立报告目录写草案。source 取 git rev-list --max-parents=0 TARGET 的第一行，project 对应 star-test.json。每个规则用仓库相对路径精确关联多个文件，anchor 取目标版本在该文件内唯一的稳定片段。设计预期可来自需求或代码推断，说明依据；未知预期留空测试列表并列入评审。

```json
{
  "project": "example",
  "source": "<根提交完整哈希>",
  "rules": [{
    "id": "ORDER-01",
    "priority": "P0",
    "rule": "已取消订单拒绝重复扣款（依据：订单状态表）",
    "files": ["src/order.py", "src/payment.py"],
    "anchor": {"file":"src/order.py","text":"if order.cancelled:"},
    "tests": ["tests/test_order.py::test_cancelled_order"],
    "design": "准备已取消订单，尝试支付，核对拒绝原因、余额及流水，清理订单"
  }]
}
```

## 计划与运行

在技能根目录调用，所有路径按实际位置替换。每次输出到新目录。

```text
python -I scripts/impact.py plan --repo APP --root QA --mapping QA/impact-rules.json --base BASE --target TARGET --output PLAN
python -I scripts/impact.py run --repo APP --root QA --mapping QA/impact-rules.json --base BASE --target TARGET --built-commit FULL_SHA --output RESULT
```

plan 仅用 Git 与 Python AST。只支持模块顶层测试函数，选择参数化函数的全部实例。重命名按删除和新增处理。对 Java、JS、TS 和 Python 新增条件用关键词提示待审位置；单独复核删除的条件、跨文件依赖和未映射文件。仅在用户要求执行时检查解释器、适配器、插件、隔离、清理和构建来源。可用 --python 指定解释器。--built-commit 是已核对构建的提交声明，工具不能自行确认二进制来源。只支持 ephemeral 和透传 pytest 节点的运行器。固定两个版本并确保计划到执行期间文件未变，run 会重新计算。无节点时停止，不扩大范围。

impact.md 用于评审，impact.json 保存文件、源码行、节点、JUnit 结果、缺口与候选条件。源码证据失效时先复核规则；缺少断言时按 design 补测后重算。实际失败保留运行退出码；执行成功但缺少映射、结果或存在跳过时返回 4。mapped_checks_passed 只代表已关联范围的核对结果。人工复核参数集完整性、断言强度和 review 条目。报告分开说明已测规则、未证实的条件与接口调用率。
