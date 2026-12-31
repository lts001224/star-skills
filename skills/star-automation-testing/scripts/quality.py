"""Project-owned business checks, dependency selection and evidence-based review."""

import hashlib
from collections import Counter
from html import escape


def scope(rules, changed):
    ids = {r["id"] for r in rules}
    if len(ids) != len(rules):
        raise ValueError("Duplicate rule")
    chosen = {r["id"]: [] for r in rules if changed.intersection(r["files"])}
    for r in rules:
        if set(r.get("depends_on", [])) - ids:
            raise ValueError("Unknown dependency: " + r["id"])
    while True:
        more = {
            r["id"]: sorted(set(r.get("depends_on", [])).intersection(chosen))
            for r in rules
            if r["id"] not in chosen
            and set(r.get("depends_on", [])).intersection(chosen)
        }
        if not more:
            return chosen
        chosen.update(more)


def designs(rule):
    """Generate candidate partitions and state pairs, without inventing outcomes."""
    spec = rule.get("design_spec", {})
    output = []
    for field, bounds in spec.get("integer", {}).items():
        lo, hi = bounds
        if type(lo) != int or type(hi) != int or lo > hi:
            raise ValueError("Invalid integer domain")
        for v in sorted({lo - 1, lo, lo + 1, (lo + hi) // 2, hi - 1, hi, hi + 1}):
            output.append(f"{field}={v} · " + ("区间内" if lo <= v <= hi else "区间外"))
    for start, events in spec.get("states", {}).items():
        for action, outcome in events.items():
            output.append(f"{start} → {action} → {outcome}")
    for row in spec.get("decisions", []):
        output.append(
            " 且 ".join(f"{k}={v}" for k, v in row["when"].items())
            + " → "
            + row["expect"]
        )
    return output


def knowledge(mapping, previous=None):
    def index(data):
        return {r["id"]: r for r in data["rules"]}

    current = index(mapping)
    if previous is None:
        return None
    if any(mapping[k] != previous[k] for k in ("source", "project")):
        raise ValueError("Unrelated knowledge snapshot")
    old = index(previous)
    return {
        "added": sorted(current.keys() - old.keys()),
        "removed": sorted(old.keys() - current.keys()),
        "updated": sorted(
            k for k in old.keys() & current.keys() if old[k] != current[k]
        ),
    }


def evidence(root, nodes):
    return {
        file: hashlib.sha256((root / file).read_bytes()).hexdigest()
        for file in sorted({n.split("::")[0] for n in nodes})
    }


def assess(report):
    rows = []
    blockers = []
    pending = []
    observed = report.get("observed", {})
    result = report.get("result", {})
    delta = report.get("delta")
    if delta and delta["removed"]:
        pending.append("规则移除需复核 " + ", ".join(delta["removed"]))
    for r in report["rules"]:
        checks = r.get("checks", [])
        if not checks:
            pending.append(r["id"] + " 缺少场景清单")
        elif set(r["tests"]) - {c.get("node") for c in checks}:
            pending.append(r["id"] + " 存在未关联场景的测试函数")
        if r.get("basis") != "confirmed" or not r.get("reference"):
            pending.append(r["id"] + " 业务预期待确认")
        if r["issues"]:
            blockers.append(r["id"] + " " + "；".join(r["issues"]))
        for defect in r.get("defects", []):
            if defect["state"] != "closed":
                blockers.append(r["id"] + " 未关闭缺陷 " + defect["id"])
        seen = set()
        for c in checks:
            if c["kind"] not in (
                "正常",
                "异常",
                "边界",
                "状态",
                "权限",
                "布局",
                "数据",
                "其他",
            ):
                raise ValueError("Unknown check kind")
            if not c["id"] or c["id"] in seen or not c["expect"].strip():
                raise ValueError("Invalid check: " + r["id"])
            seen.add(c["id"])
            node = c.get("node")
            if node and node not in r["tests"]:
                raise ValueError("Unmapped check: " + c["id"])
            statuses = []
            if result and node in r["selected"]:
                key = node.split("::")[1]
                if "parameter" in c:
                    key += f"[{c['parameter']}]"
                statuses = [
                    v["status"] for v in observed.get(node, []) if v["name"] == key
                ]
            state = "未执行" if not result else "缺少证据"
            if not node:
                state = "待补用例"
            elif statuses:
                state = "通过" if statuses == ["passed"] else "/".join(statuses)
            if state not in ("通过", "未执行"):
                (blockers if r["priority"] == "P0" else pending).append(
                    r["id"] + "/" + c["id"] + " " + state
                )
            rows.append(dict(c, rule=r["id"], priority=r["priority"], state=state))
    if result:
        registered = {(c.get("node"), c.get("parameter")) for c in rows}
        for node, cases in observed.items():
            for case in cases:
                name = case["name"]
                param = name.split("[", 1)[1][:-1] if "[" in name else None
                if (node, param) not in registered:
                    pending.append("未登记的执行实例 " + name)
    if report["unmapped"]:
        pending.append("未映射文件 " + ", ".join(report["unmapped"]))
    if report["review"]:
        pending.append(f"新增条件 {len(report['review'])} 处需复核")
    if not rows:
        pending.append("未建立可计量场景")
    if result and result["status"] != "passed":
        blockers.append("测试运行未通过")
    verdict = (
        "仅计划"
        if not result
        else "阻塞"
        if blockers
        else "需评审"
        if pending
        else "已满足映射范围检查"
    )
    counts = Counter()
    passed = Counter()
    for row in rows:
        for label in ("全部场景", row["priority"], row["kind"]):
            counts[label] += 1
            passed[label] += int(row["state"] == "通过")
    if report["rules"]:
        counts["完整通过的规则"] = len(report["rules"])
        for r in report["rules"]:
            associated = [c for c in rows if c["rule"] == r["id"]]
            if (
                associated
                and not r["issues"]
                and all(c["state"] == "通过" for c in associated)
                and set(r["tests"]) == {c["node"] for c in associated}
            ):
                passed["完整通过的规则"] += 1
    return {
        "verdict": verdict,
        "blockers": blockers,
        "pending": pending,
        "checks": rows,
        "metrics": {k: [passed[k], v] for k, v in counts.items()},
        "candidates": {
            r["id"]: designs(r) for r in report["rules"] if r.get("design_spec")
        },
    }


def render(report, out):
    q = assess(report)
    run = report.get("result", {}).get("run_id", "未执行")

    def e(value):
        return escape(str(value))

    body = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Star · 变更质量评审</title><style>body{font:16px/1.65 system-ui;color:#17304a;background:#f5f8fc;max-width:1100px;margin:4% auto;padding:16px}h1{font-size:30px}h2{margin-top:32px;font-size:20px}strong{display:inline-block;background:white;padding:12px 18px;margin:3px;border-radius:10px}table{background:white;border-collapse:collapse;width:100%}td,th{padding:10px;text-align:left;border-bottom:1px solid #dfebf1}small{color:#456482}details{padding:6px;overflow-wrap:anywhere}a{color:#1061aa}</style>"""
    body += f"<small>STAR QA / {e(report['project'])} · {e(report['target'][:10])} · {e(run)}</small><h1>变更质量评审 · {e(q['verdict'])}</h1>"
    body += "".join(
        f"<strong>{e(k)}　{p}/{n}</strong>" for k, (p, n) in q["metrics"].items()
    )
    body += f"<p>本次影响 {len(report['rules'])} 条规则 · {len(report['nodes'])} 个测试函数 · {len(report['unmapped'])} 个未映射文件</p>"
    body += "<p>分母仅含本次影响范围内已登记场景。候选设计不计入通过数，结果不代表全项目覆盖率。</p>"
    if report.get("delta"):
        delta = report["delta"]
        body += f"<p>知识库对比 · 新增 {len(delta['added'])} · 更新 {len(delta['updated'])} · 移除 {len(delta['removed'])}</p>"
    for label, items in [("阻塞项", q["blockers"]), ("待评审", q["pending"])]:
        if items:
            body += (
                "<h2>" + label + "</h2>" + "".join(f"<div>{e(x)}</div>" for x in items)
            )
    body += "<h2>实际场景证据</h2><table><tr><th>规则</th><th>类型</th><th>场景与预期</th><th>状态</th></tr>"
    for c in q["checks"]:
        body += f"<tr><td>{e(c['rule'])}</td><td>{e(c['kind'])}</td><td><details><summary>{e(c['expect'])}</summary>{e(c['id'])} · {e(c.get('node', '待补'))} {e(c.get('parameter', ''))}</details></td><td>{e(c['state'])}</td></tr>"
    body += "</table><h2>业务规则及候选设计</h2>"
    for r in report["rules"]:
        reason = ", ".join(r["via"]) or "直接变更"
        body += f"<details><summary>{e(r['id'])} · {e(r['rule'])} · {e(reason)}</summary>{e(r['anchor']['file'])} {e(r['lines'])}<br>{e(r['design'])}"
        for item in q["candidates"].get(r["id"], []):
            body += "<div>" + e(item) + "</div>"
        body += "</details>"
    body += "<h2>新增条件</h2>"
    for change in report["review"]:
        body += f"<details><summary>{e(change['kind'])} · {e(change['file'])}:{change['line']}</summary>{e(change['check'])}</details>"
    body += '<p><a href="impact.json">运行证据 JSON</a> · <a href="impact.md">变更清单</a></p>'
    (out / "quality.html").write_text(body + "</html>", encoding="utf8")
    return q
