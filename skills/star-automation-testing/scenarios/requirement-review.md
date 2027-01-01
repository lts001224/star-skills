# 需求评审与用例设计

只评审时给出规则、疑问与影响后停止。已有设计 JSON 仅自检或导出直接看下方命令。需解析 DOCX 或契约时才查 references/intake.md。仅设计不启动服务、设备或执行用例。已选长期或复用模式时，按入口策略在交付前登记变更，沿用已有回答。

1. 确定范围、版本和终端。先独立列需求 → 规则 → 必测点，再设计用例。保留原文位置；区分已确认、实现推断和待确认。冲突、遗漏、无依据的预期写入疑问并说明影响。无法设计的规则也要登记。
2. 默认覆盖正常路径、无效等价类、失败后状态。只读命中的 references/test-design/<名称>.md，每类一次。字段范围 boundary，多条件/状态 state，身份隔离 permission，跨表/刷新 consistency，并发/重试 concurrency，故障恢复 exception，金额 money，时间 time，界面 ui，移动特有 mobile。只取相关段落，不遍历目录。
3. 一例一个验证目标，写出可复现初态、具体输入、顺序步骤、可验证结果与清理。优先项目标准，否则 P0 核心中断/越权/严重数据错误、P1 主要功能、P2 次要体验。复核遗漏分支、冗余、可执行性及依据。仅聊天输出可直接给表并注明人工复核范围。
4. 落盘默认在项目 testcases/manual/<新批次>/；无项目用 ~/StarQA/Star-Runs/manual-<新批次>/。按 [格式](../references/test-design/output.md) 写 cases.json，执行下方自检，按需加 Excel 参数。修正结构错误，保留真实缺口。只回报路径、数量、缺口和待确认项。设计覆盖不代表执行。

$skill 为安装目录。

python -X utf8 -E "$skill/scripts/cases.py" cases.json --xlsx 用例.xlsx

示例：使用 $star-automation-testing 只为商品收藏设计 API 手工用例，自检并导出 Excel，不执行。
