"""Offline gap analysis for verified Star reports. Never starts a target."""

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design
from knowledge import normalize


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save(p, x):
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2), encoding="utf8")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot(root):
    k = root / "knowledge"
    meta = read(root / "analysis.json")
    stats = read(k / "summary.json")
    data = read(root / "qa/reports/summary.json")
    require(
        meta["status"] == data["status"] in ("passed", "failed")
        and meta["phase"] == "complete",
        "No completed test run",
    )
    require(
        meta["result"]["run_id"] == data["run_id"]
        and meta["commit"] == stats["commit"],
        "Run or version mismatch",
    )
    tests = data["tests"]
    junit = ET.parse(root / "qa/reports/junit.xml")
    counts = dict(passed=0, failed=0, errors=0, skipped=0)
    for case in junit.iter("testcase"):
        key = next(
            (
                k
                for tag, k in [
                    ("error", "errors"),
                    ("failure", "failed"),
                    ("skipped", "skipped"),
                ]
                if case.find(tag) is not None
            ),
            "passed",
        )
        counts[key] += 1
    require(
        tests["total"] == sum(counts.values()) > 0
        and all(tests[key] == v for key, v in counts.items()),
        "JUnit counts disagree",
    )
    require(
        meta["result"]["tests"] == tests
        and (
            data["status"] != "passed"
            or (tests["passed"] > 0 and not tests["errors"] and not tests["failed"])
        ),
        "Invalid result",
    )
    sources = {}
    for item in read(k / "api_inventory.json"):
        if item["eligible"]:
            sources.setdefault(item["route"], []).append(
                dict(
                    file=item["file"],
                    line=item["line"],
                    handler=item["owner"] + "." + item["method"],
                )
            )
    scope = set(sources)
    measured = set(read(root / "qa/routes.json"))
    routes = data["routes"]
    absent = set(routes["missing"])
    require(
        scope
        and scope <= measured
        and absent <= measured
        and len(measured) == routes["declared"]
        and len(measured - absent) == routes["called"],
        "Incomplete measurement",
    )
    missed = scope & absent
    require(
        stats["eligible"] == len(scope)
        and stats["called"] == len(scope - missed)
        and set(read(k / "gaps.json")["uncalled"]) == missed,
        "Scope mismatch",
    )
    rules = read(k / "test_matrix.json")
    require(
        len({r["id"] for r in rules}) == len(rules) == stats["rules"]
        and sum(r["status"] == "关联用例通过" for r in rules) == stats["passed"],
        "Rule counts disagree",
    )
    return dict(
        repository=meta["repository"],
        commit=meta["commit"],
        run=data["run_id"],
        tests=counts,
        scope=scope,
        hits=scope - missed,
        sources=sources,
        rules=rules,
    )


def metrics(s):
    return dict(
        repository=s["repository"],
        commit=s["commit"],
        run=s["run"],
        tests=s["tests"],
        called=len(s["hits"]),
        eligible=len(s["scope"]),
        percent=round(100 * len(s["hits"]) / len(s["scope"]), 2),
        rules=len(s["rules"]),
        verified=sum(r["status"] == "关联用例通过" for r in s["rules"]),
    )


def compare(old, new):
    require(old["repository"] == new["repository"], "Different repositories")
    require(old["run"] != new["run"], "Same run cannot be its own baseline")
    common = old["scope"] & new["scope"]
    previous = old["hits"] & common
    current = new["hits"] & common
    return dict(
        before=metrics(old),
        after=metrics(new),
        common=len(common),
        percentage_points=round((len(current) - len(previous)) * 100 / len(common), 2)
        if common
        else None,
        gained=sorted(current - previous),
        lost=sorted(previous - current),
        added=sorted(new["scope"] - common),
        removed=sorted(old["scope"] - common),
    )


def risk(route):
    method, path = route.lower().split(" ", 1)
    if re.search(
        r"order|pay|refund|stock|settle|checkout|transfer|invoice|balance", path
    ):
        return "P0", "涉及订单、结算、资金或库存"
    if re.search(
        r"login|logout|register|user|profile|address|role|auth|permission", path
    ):
        return "P1", "账号、个人数据或权限流程"
    if method != "get" or re.search(r"cart|goods|favorite|product", path):
        return "P1", "业务操作或核心商品流程"
    return "P2", "其余查询或页面"


def plan(s):
    rows = []
    for route in sorted(s["scope"] - s["hits"]):
        priority, reason = risk(route)
        rows.append(
            dict(
                kind="route",
                key=route,
                priority=priority,
                reason=reason,
                sources=s["sources"][route],
            )
        )
    for r in s["rules"]:
        if r["status"] != "关联用例通过":
            rows.append(
                dict(
                    kind="rule",
                    key=r["id"],
                    priority="P0" if r["status"] in ("失败", "常量冲突") else "P1",
                    reason=r["status"],
                    description=r["description"],
                    sources=r["evidence"],
                )
            )
    return sorted(rows, key=lambda x: (x["priority"], x["kind"], x["key"]))


def generate(out, s, rows, approved):
    pending = {x["key"]: x for x in rows if x["kind"] == "route"}
    if approved is not None:
        require(
            approved["repository"] == s["repository"]
            and approved["commit"] == s["commit"],
            "Source mismatch",
        )
    drafts = []
    for row in rows:
        key = row["key"]
        if row["kind"] == "rule":
            checks = [
                row["description"],
                "核对规则来源和独立预期",
                "验证正常、拒绝和持久化结果",
            ]
        elif key.startswith("GET "):
            checks = [
                "确定允许访问的角色与已知样本",
                "核对响应中的关键字段或页面内容",
                "验证空数据场景，核查是否有副作用",
            ]
        else:
            checks = [
                "仅在隔离环境准备唯一业务数据",
                "验证操作结果和数据库变化",
                "验证重复操作及失败后的数据一致性",
                "按主键清理并核对恢复",
            ]
        if approved and row["kind"] == "route":
            checks = approved.get("scenarios", {}).get(key, checks)
            require(
                isinstance(checks, list) and all(isinstance(c, str) for c in checks),
                "Invalid scenario",
            )
        drafts.append(dict(**row, checks=checks, status="待核对"))
    save(out / "drafts.json", drafts)
    if approved is None:
        return []
    require(
        approved["repository"] == s["repository"] and approved["commit"] == s["commit"],
        "Review belongs to a different source version",
    )
    ops = []
    for case in approved["cases"]:
        route = case["operation"]
        require(
            route in pending and case.get("evidence") and case.get("read_only") is True,
            "Only reviewed read-only gaps may be generated",
        )
        ops.append(
            dict(
                operation=route,
                responses={str(case["status"]): dict(required=[], type=None)},
            )
        )
    unique = {op["operation"]: op for op in ops}
    cases = design.compile_cases(list(unique.values()), approved)
    dest = out / "pending"
    dest.mkdir()
    save(
        dest / "reviewed.json",
        dict(base_env="STAR_TARGET", auth="none", header="", cases=cases),
    )
    save(dest / "review.json", approved)
    template = Path(__file__).resolve().parents[1] / "assets/test_reviewed.py"
    shutil.copyfile(template, dest / "reviewed_get.py")
    return cases


def render(out, s, rows, comparison, cases):
    esc = html.escape
    counts = {k: sum(r["priority"] == k for r in rows) for k in ("P0", "P1", "P2")}
    save(
        out / "plan.json",
        dict(
            baseline=metrics(s),
            priorities=counts,
            items=rows,
            generated=len(cases),
            executed=0,
        ),
    )
    diff = "未提供前一轮报告"
    if comparison:
        save(out / "comparison.json", comparison)
        a, b = comparison["before"], comparison["after"]
        diff = f"""历史通过用例 {a["tests"]["passed"]} → {b["tests"]["passed"]}　·　接口调用 {a["called"]}/{a["eligible"]} → {b["called"]}/{b["eligible"]}<br>
        两次共同接口 {comparison["common"]} 个，调用率变化 {comparison["percentage_points"] if comparison["common"] else "不可比"} 个百分点。新增调用 {len(comparison["gained"])}，不再调用 {len(comparison["lost"])}，清单新增 {len(comparison["added"])}，移除 {len(comparison["removed"])}。 <a href="comparison.json">对比明细</a>"""
    tabs = "".join(
        f'<button onclick="choose(this)" data-filter="{key}">{key} · {n}</button>'
        for key, n in counts.items()
    )
    scenarios = {(d["kind"], d["key"]): d["checks"] for d in read(out / "drafts.json")}
    selected = {c["origin"] for c in cases}
    lines = []
    for row in rows:
        steps = "<br>".join(esc(step) for step in scenarios[row["kind"], row["key"]])
        sources = "<br>".join(esc(f"{e['file']}:{e['line']}") for e in row["sources"])
        lines.append(
            f"""<tr data-priority="{row["priority"]}"><td>{row["priority"]}</td><td>{esc(row["key"])}<details><summary>查看场景</summary>{steps}</details></td><td>{esc(row["reason"])}</td><td>{sources}</td><td>{"已生成，未执行" if row["key"] in selected else "待核对"}</td></tr>"""
        )
    link = '<a href="pending/review.json">已生成用例</a>' if cases else ""
    page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Star QA · 补测计划</title>
<style>body{{font:15px/1.6 system-ui;max-width:1240px;margin:3% auto;padding:18px;color:#163453}}h1{{font-size:32px}}p{{padding:16px;background:#eef5ff;border-radius:10px}}button{{padding:9px 18px;background:#edf1f5;color:#163453;border:0;border-radius:8px;margin:6px;cursor:pointer}}button.active{{background:#1751a3;color:white}}table{{width:100%;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #dde6ef;overflow-wrap:anywhere}}td:nth-child(4){{max-width:340px;font-size:12px}}a{{color:#1351a7}}</style>
<b>STAR QA　/　6.0 PREVIEW　·　{esc(s["repository"])}</b>
<h1>补测计划 · {len(s["scope"] - s["hits"])} 个接口未观察到调用</h1>
{diff}<p>本阶段生成 {len(cases)} 条用例，执行 0 条。统计仅含框架 HTTP 客户端。未观察到调用的接口可能已由 UI 覆盖。优先级由业务关键词与请求方式初筛，仍需复核。</p>
<a href="drafts.json">检查清单与源码位置</a>　{link}<br>
<button class="active" onclick="choose(this)" data-filter="">全部</button>{tabs}
<table><thead><tr><th>风险</th><th>接口或规则</th><th>排序依据</th><th>源码定位</th><th>进度</th></tr></thead><tbody>{"".join(lines)}</tbody></table>
<script>function choose(b){{document.querySelectorAll('button').forEach(x=>x.classList.toggle('active',x===b));document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!!b.dataset.filter&&r.dataset.priority!==b.dataset.filter)}}</script></html>"""
    (out / "index.html").write_text(page, encoding="utf8")
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("current", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--approved", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    current = snapshot(args.current)
    comparison = compare(snapshot(args.previous), current) if args.previous else None
    rows = plan(current)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    cases = generate(out, current, rows, read(args.approved) if args.approved else None)
    counts = render(out, current, rows, comparison, cases)
    print(
        json.dumps(
            dict(
                report=str(out / "index.html"),
                priorities=counts,
                generated=len(cases),
                executed=0,
            )
        )
    )


if __name__ == "__main__":
    main()
