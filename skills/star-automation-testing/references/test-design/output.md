# cases.json（UTF-8，独立于自动化 review.json）

按下例组织。每条需求至少登记一条规则，每条规则列出独立评审的必测点；多例可对应同一点。source 定位版本和条款，basis 可选，默认继承规则来源。status 取 已确认 / 实现推断 / 待确认。questions 可省略，填疑问及影响。auto 取 是 / 否 / 部分 / 待确认，note 可选。所有字段为文本，只有下列数组例外。

~~~json
{
 "requirements":[{"id":"D1","module":"预约","text":"可取消预约","source":"需求 v1 §2"}],
 "rules":[{"id":"R1","req":"D1","text":"仅待处理可取消","status":"已确认","risk":"错误取消","points":["待处理","已完成"]}],
 "cases":[{"id":"C1","rule":"R1","point":"待处理","title":"取消待处理预约","platform":"Web","type":"状态迁移","priority":"P1","pre":"本人登录，预约 A 待处理","data":"预约 A","steps":"打开 A，确认取消，刷新列表","expected":"A 显示已取消","cleanup":"移除测试预约 A","auto":"是"}],
 "questions":["已完成时提示语未定义，影响拒绝断言"]
}
~~~

示例刻意缺少第二个点。脚本默认在输入旁生成 <文件名>.review.json。退出码 0 结构检查通过，1 存在缺口、疑问或未确认规则，2 输入错误或导出失败。仅 0/1 可导出，换新批次避免覆盖。自检只比较登记点、字段、关联和重复，不证明业务正确。Excel 需要同一解释器安装 openpyxl 3.1（python -m pip install "openpyxl>=3.1,<4"），纯自检仅用标准库。
