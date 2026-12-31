"""Offline design review. No application imports or network access."""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

FIELDS = {
    "requirements": "id module text source",
    "rules": "id req text status risk",
    "cases": "id rule point title platform type priority pre data steps expected cleanup auto",
}
OPTIONS = {
    "status": ("已确认", "实现推断", "待确认"),
    "priority": ("P0", "P1", "P2"),
    "auto": ("是", "否", "部分", "待确认"),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def clean(value, label):
    check(isinstance(value, str) and value.strip(), f"{label} 缺少文本")
    check(
        len(value) <= 32767
        and not re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\ufffe\uffff]", value),
        f"{label} 超长或含非法字符",
    )
    return value.strip()


def strings(values, label):
    check(isinstance(values, list), f"{label} 应为数组")
    return [clean(v, label) for v in values]


def read_rows(doc, name):
    rows = doc.get(name)
    check(
        isinstance(rows, list) and (rows or name != "requirements"), f"检查 {name} 数组"
    )
    result = {}
    for i, row in enumerate(rows, 1):
        label = f"{name}[{i}]"
        check(isinstance(row, dict), f"{label} 应为对象")
        item = {}
        for field in FIELDS[name].split():
            value = clean(row.get(field), f"{label}.{field}")
            if field in OPTIONS:
                check(value in OPTIONS[field], f"{label}.{field} 取值错误")
            item[field] = value
        key = item["id"]
        check(key not in result, f"{name} 编号重复 {key}")
        if name == "rules":
            points = strings(row.get("points"), key)
            check(points and len(set(points)) == len(points), f"{key} 必测点为空或重复")
            item["points"] = points
        if name == "cases":
            for field in ("basis", "note"):
                if field in row:
                    item[field] = clean(row[field], f"{key}.{field}")
        result[key] = item
    return result


def review(doc):
    check(isinstance(doc, dict), "输入应为对象")
    reqs, rules, cases = (read_rows(doc, name) for name in FIELDS)
    issues = [
        ["待澄清", "项目", q] for q in strings(doc.get("questions", []), "questions")
    ]
    links = {}
    mapped = set()
    for rid, rule in rules.items():
        check(rule["req"] in reqs, f"{rid} 需求不存在")
        mapped.add(rule["req"])
        for point in rule["points"]:
            links[rid, point] = []
        if rule["status"] != "已确认":
            issues.append([rule["status"], rid, rule["text"]])
    for did in reqs:
        if did not in mapped:
            issues.append(["未拆规则", did, reqs[did]["text"]])
    signatures = {}
    for cid, case in cases.items():
        key = case["rule"], case["point"]
        check(key in links, f"{cid} 规则或必测点不存在")
        links[key].append(cid)
        signature = tuple(
            " ".join(case[k].split()) for k in ("platform", "pre", "data", "steps")
        )
        if signature in signatures:
            other = signatures[signature]
            kind = (
                "疑似重复"
                if case["expected"] == cases[other]["expected"]
                else "预期可能冲突"
            )
            issues.append([kind, cid, other])
        else:
            signatures[signature] = cid
        if case["expected"] in (
            "正常",
            "正确",
            "符合预期",
            "操作成功",
            "成功",
            "失败",
            "无异常",
        ) or any(marker in case["expected"] for marker in ("待确认", "TBD", "待定")):
            issues.append(["预期需细化", cid, case["expected"]])
    for (rid, point), ids in links.items():
        if not ids:
            issues.append(["缺用例", rid, point])
    stats = {
        "需求": len(reqs),
        "规则": len(rules),
        "必测点": len(links),
        "有用例的点": sum(bool(ids) for ids in links.values()),
        "用例": len(cases),
        "问题": len(issues),
    }
    report = {
        "summary": stats,
        "issues": issues,
        "trace": [[rules[r]["req"], r, p, ids] for (r, p), ids in links.items()],
    }
    return report, reqs, rules, cases


def export(path, report, reqs, rules, cases):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    book = Workbook()
    book.remove(book.active)

    def sheet(name, headers, widths, rows, freeze="B2"):
        ws = book.create_sheet(name)
        ws.freeze_panes = freeze
        ws.sheet_view.showGridLines = False
        for i, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        ws.append(headers.split())
        for row in rows:
            for v in row:
                if isinstance(v, str):
                    clean(v, name)
            ws.append(row)
        for i, row in enumerate(ws.rows, 1):
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = (
                        "s"  # Treat untrusted source text as literal, even "=...".
                    )
                bg = "14354D" if i == 1 else ("EAF4F6" if i % 2 == 0 else "FFFFFF")
                if i > 1 and cell.value in ("缺用例", "待确认", "P0", "需复核"):
                    bg = "FFE1C7"
                cell.fill = PatternFill("solid", fgColor=bg)
                cell.font = Font(
                    name="Microsoft YaHei",
                    size=10,
                    bold=i == 1,
                    color="FFFFFF" if i == 1 else "17364D",
                )
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            lines = 1
            for cell, width in zip(row, widths):
                capacity = int(width * 0.88)
                count = 0
                for line in str(cell.value).splitlines():
                    size = sum(
                        2 if unicodedata.east_asian_width(ch) in "WF" else 1
                        for ch in line
                    )
                    count += max(1, (size + capacity - 1) // capacity)
                lines = max(lines, count)
            ws.row_dimensions[i].height = (
                28 if i == 1 else min(408, max(36, 14 + 18 * lines))
            )
        ws.auto_filter.ref = ws.dimensions
        return ws

    sheet(
        "设计概览",
        "指标 结果",
        [24, 86],
        [
            ["自检", "需复核" if report["issues"] else "结构检查通过"],
            *report["summary"].items(),
            ["范围", "仅核对已登记的设计点。未执行业务测试。"],
        ],
    )
    rows = []
    for c in cases.values():
        rule = rules[c["rule"]]
        req = reqs[rule["req"]]
        rows.append(
            [
                c["id"],
                c["title"],
                c["priority"],
                req["module"],
                c["platform"],
                c["type"],
                c["pre"],
                c["data"],
                c["steps"],
                c["expected"],
                c["cleanup"],
                c["auto"],
                "未执行",
                None,
                None,
                req["id"],
                rule["id"],
                c["point"],
                rule["status"],
                c.get("basis", req["source"]),
                c.get("note"),
            ]
        )
    ws = sheet(
        "手工用例",
        "用例编号 标题 优先级 模块 终端 类型 前置条件 测试数据 操作步骤 预期结果 清理 自动化适用 执行状态 实际结果 缺陷编号 需求编号 规则编号 必测点 依据状态 预期依据 备注",
        [
            15,
            32,
            11,
            16,
            14,
            17,
            35,
            28,
            47,
            48,
            25,
            14,
            14,
            32,
            16,
            14,
            14,
            22,
            16,
            44,
            24,
        ],
        rows,
        "D2",
    )
    if rows:
        dv = DataValidation(
            type="list", formula1='"未执行,通过,失败,阻塞,跳过"', showErrorMessage=True
        )
        ws.add_data_validation(dv)
        dv.add(f"M2:M{len(rows) + 1}")
    sheet(
        "需求",
        "编号 模块 需求 来源",
        [14, 20, 55, 65],
        (list(r.values()) for r in reqs.values()),
    )
    sheet(
        "规则与风险",
        "规则编号 需求编号 业务规则 依据状态 影响",
        [16, 16, 60, 18, 46],
        (
            [r[k] for k in ("id", "req", "text", "status", "risk")]
            for r in rules.values()
        ),
    )
    sheet(
        "追溯矩阵",
        "需求编号 规则编号 必测点 用例编号 设计状态",
        [16, 16, 42, 45, 18],
        (
            [d, r, p, ", ".join(ids) or "—", "已设计" if ids else "缺用例"]
            for d, r, p, ids in report["trace"]
        ),
    )
    sheet("自检与疑问", "类别 关联 说明", [22, 18, 88], report["issues"])
    from io import BytesIO

    buf = BytesIO()
    book.save(buf)
    with path.open("xb") as handle:
        handle.write(buf.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--xlsx", type=Path)
    args = parser.parse_args()
    try:
        result = review(json.loads(args.input.read_text("utf-8-sig")))
        report = result[0]
        target = args.input.with_suffix(".review.json")
        if args.xlsx:
            check(args.xlsx.suffix.lower() == ".xlsx", "请指定 .xlsx 文件")
            check(not args.xlsx.exists(), "Excel 已存在，请换新文件名")
            export(args.xlsx, *result)
        target.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
        )
        print(json.dumps(report["summary"], ensure_ascii=False))
        return int(bool(report["issues"]))
    except (ValueError, OSError, ImportError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
