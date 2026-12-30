"""Static Spring and SQL inventory with explicit business test evidence."""

import base64
import html
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path


def save(folder, name, data):
    (folder / (name + ".json")).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )


def load(folder, name):
    return json.loads((folder / (name + ".json")).read_text(encoding="utf8"))


def scan_java(src, files, folder, notes):
    records = []
    if not files:
        notes.append("未发现标准 src/main/java，未分析 Spring 接口。")
        return records
    options = [
        Path(os.environ[x]) / "bin/java.exe" for x in ("STAR_JDK", "JAVA_HOME") if x in os.environ
    ]
    if "LOCALAPPDATA" in os.environ:
        options.extend(
            (Path(os.environ["LOCALAPPDATA"]) / "StarQA/ruoyi").glob("jdk*/bin/java.exe")
        )
    java = next((str(x) for x in options if x.is_file()), shutil.which("java"))
    if not java:
        notes.append("缺少 JDK 17+，未执行 Java 分析。")
        return []
    listing = folder / "java-files.txt"
    listing.write_text("\n".join(p.relative_to(src).as_posix() for p in files), encoding="utf8")
    helper = Path(__file__).resolve().parents[1] / "assets/SourceInventory.java"
    try:
        proc = subprocess.run(
            [java, "-Xmx384m", "-Dfile.encoding=UTF-8", helper, src, listing],
            cwd=folder,
            capture_output=True,
            timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired):
        notes.append("JDK 不可用或解析超时。")
        return []
    if proc.returncode:
        notes.append("Java 解析失败，检查 JDK 版本。")
        return []
    for line in proc.stdout.decode("ascii").splitlines():
        if line.startswith("errors="):
            if line != "errors=0":
                notes.append("Java 解析器报告 " + line + "，清单可能不完整。")
            continue
        file, num, owner, method, kind, *values = [
            base64.b64decode(v).decode("utf8") for v in line.split("\t")
        ]
        records.append(
            dict(file=file, line=int(num), owner=owner, method=method, kind=kind, values=values)
        )
    return records


def schema(src, files):
    tables = {}
    edges = []
    for path in files:
        raw = path.read_text(encoding="utf8", errors="replace")
        for m in re.finditer(
            r"(?im)^\s*create\s+table\s+(?:if\s+not\s+exists\s+)?[^\w]?(\w+)[^\w(]?\s*\(([^;]+)\)\s*(?:engine|;|auto_increment)",
            raw,
        ):
            table, body = m.groups()
            fields = []
            primary = []
            for row in body.splitlines():
                col = re.match(r"\s*[\x60\"]?(\w+)[\x60\"]?\s+([a-zA-Z]+)", row)
                if col and col[1].lower() not in {
                    "constraint",
                    "foreign",
                    "unique",
                    "primary",
                    "key",
                    "index",
                    "check",
                }:
                    fields.append(col[1])
                    if re.search("primary key", row, re.I):
                        primary.append(col[1])
            pk = re.search(r"primary\s+key\s*\(([^)]+)", body, re.I)
            if pk:
                primary = re.findall(r"\b[a-zA-Z_]\w*", pk[1])
            for fk in re.finditer(
                r"foreign\s+key\s*\(\W*(\w+)\W*\)\s*references\s+\W*(\w+)\W*\(\W*(\w+)", body, re.I
            ):
                edges.append(
                    dict(source=table + "." + fk[1], target=fk[2] + "." + fk[3], basis="DDL")
                )
            tables[table] = dict(
                columns=fields,
                primary=primary,
                file=path.relative_to(src).as_posix(),
                line=raw.count("\n", 0, m.start()) + 1,
            )
    for table, row in tables.items():
        for col in row["columns"]:
            if not col.endswith("_id") or row["primary"] == [col]:
                continue
            matches = [t for t, r in tables.items() if t != table and r["primary"] == [col]]
            if len(matches) == 1 and not any(e["source"] == table + "." + col for e in edges):
                edges.append(
                    dict(
                        source=table + "." + col,
                        target=matches[0] + "." + col,
                        basis="同名主键推断，待核实",
                    )
                )
    return tables, edges


def normalize(route):
    return re.sub(r"\{[\w-]+\}", "{id}", route)


def extract(work, info):
    src = work / "source"
    folder = work / "knowledge"
    folder.mkdir(exist_ok=True)
    notes = []
    paths = [
        p
        for p in src.rglob("*")
        if p.suffix in (".java", ".sql")
        and p.is_file()
        and not p.is_symlink()
        and p.resolve().is_relative_to(src)
        and ".git" not in p.parts
    ]
    java = [
        p
        for p in paths
        if p.suffix == ".java" and "/src/main/java/" in p.as_posix() and "\n" not in p.name
    ]
    sql = [p for p in paths if p.suffix == ".sql"]
    if len(java) > 3000 or any(p.stat().st_size > 3000000 for p in java):
        notes.append("Java 源码超出自动分析范围。")
        java = []
    records = scan_java(src, java, folder, notes)
    tables, edges = schema(src, [p for p in sql if p.stat().st_size <= 20000000])
    routes = []
    for r in records:
        if r["kind"] != "api":
            continue
        verb, path, params = r["values"]
        name = normalize(verb + " " + path)
        eligible = (
            verb in ("GET", "POST", "PUT", "DELETE", "PATCH")
            and bool(re.fullmatch(r"[/\w.{}-]+", path))
            and all(seg == "{id}" or not any(c in seg for c in "{}") for seg in name.split("/"))
        )
        routes.append(dict(**r, route=name, eligible=eligible))
    save(folder, "api_inventory", routes)
    save(folder, "business_candidates", [r for r in records if r["kind"] != "api"])
    save(folder, "database_schema", tables)
    save(folder, "relationships", edges)
    save(
        folder,
        "modules",
        {k: sum(r["owner"] == k for r in routes) for k in sorted({r["owner"] for r in routes})},
    )
    info["knowledge"] = dict(
        commit=info["commit"],
        java=len(java),
        mappings=len(routes),
        tables=len(tables),
        relationships=len(edges),
        notes=notes,
    )
    save(folder, "project", info["knowledge"])


def instrument(work):
    folder = work / "knowledge"
    inventory = work / "qa/routes.json"
    if not (folder / "api_inventory.json").exists():
        return
    routes = sorted({r["route"] for r in load(folder, "api_inventory") if r["eligible"]})
    if not routes:
        return
    original = json.loads(inventory.read_text(encoding="utf-8-sig")) if inventory.exists() else []
    save(folder, "declared", original)
    save(work / "qa", "routes", routes + [r for r in original if normalize(r) not in routes])


def matrix(records, rules, results):
    rows = []
    for rule in rules:
        matches = [
            r
            for r in records
            if r["kind"] == "candidate"
            and r["owner"] == rule["owner"]
            and r["method"] == rule["method"]
            and rule["token"] in r["values"][0].split(",")
        ]
        status = "未执行"
        if len(matches) != 1:
            status = "源码待复核"
        elif "constant" in rule:
            values = [
                r["values"][1]
                for r in records
                if r["kind"] == "constant" and r["values"][0] == rule["token"]
            ]
            if values != [str(rule["constant"])]:
                status = "常量冲突"
        if status == "未执行" and results is not None:
            states = [results.get(name, "缺少用例") for name in rule["tests"]]
            if "失败" in states:
                status = "失败"
            elif states and all(state == "通过" for state in states):
                status = "关联用例通过"
            else:
                status = "待补测"
        rows.append(dict(**rule, status=status, evidence=matches))
    return rows


def finish(work, info, rules):
    folder = work / "knowledge"
    if not (folder / "project.json").exists():
        return
    data = info.get("result", {})
    xml = work / "qa/reports/junit.xml"
    states = None
    if (
        data.get("run_id")
        and xml.exists()
        and data.get("status") in ("passed", "failed")
        and info.get("phase") == "complete"
    ):
        states = {}
        for case in ET.parse(xml).iter("testcase"):
            key = case.get("classname") + "." + case.get("name")
            states[key] = (
                "失败"
                if case.find("failure") is not None or case.find("error") is not None
                else "跳过"
                if case.find("skipped") is not None
                else "通过"
            )
    records = load(folder, "business_candidates")
    rows = matrix(records, rules, states)
    used = {(m["file"], m["line"]) for r in rows for m in r["evidence"]}
    pending = [
        r for r in records if r["kind"] == "candidate" and (r["file"], r["line"]) not in used
    ]
    save(folder, "review_queue", pending)
    save(folder, "business_rules", rules)
    save(folder, "test_matrix", rows)
    routes = load(folder, "api_inventory")
    found = {r["route"] for r in routes if r["eligible"]}
    hits = None
    if states is not None and data.get("routes") and (folder / "declared.json").exists():
        hits = found - set(data["routes"]["missing"])
    extra = []
    if hits is not None:
        extra = sorted(
            {normalize(x) for x in load(folder, "declared")}
            - found
            - set(data["routes"]["missing"])
        )
    summary = info["knowledge"]
    summary.update(
        eligible=len(found),
        additional_calls=extra,
        called=len(hits) if hits is not None else None,
        rules=len(rows),
        passed=sum(r["status"] == "关联用例通过" for r in rows),
    )
    save(folder, "summary", summary)
    save(
        folder,
        "gaps",
        dict(
            uncalled=sorted(found - hits) if hits is not None else None,
            review=[r["id"] for r in rows if r["status"] != "关联用例通过"],
        ),
    )
    esc = html.escape

    def source(r):
        return esc(r["file"] + ":" + str(r["line"]))

    def table(columns, items):
        return (
            "<table><tr>"
            + "".join("<th>" + esc(c) + "</th>" for c in columns)
            + "</tr>"
            + "".join(
                "<tr>" + "".join("<td>" + str(c) + "</td>" for c in row) + "</tr>" for row in items
            )
            + "</table>"
        )

    rules_table = table(
        ["规则", "核验状态", "源码定位", "关联用例"],
        [
            (
                esc(r["description"]),
                r["status"],
                "<br>".join(map(source, r["evidence"])),
                "<br>".join(esc(t) for t in r["tests"]),
            )
            for r in rows
        ],
    )
    api_table = table(
        ["请求", "调用记录", "控制器", "源码定位"],
        [
            (
                esc(r["route"]),
                "不计入"
                if not r["eligible"]
                else "未统计"
                if hits is None
                else "已调用"
                if r["route"] in hits
                else "未观察到",
                esc(r["owner"] + "." + r["method"]),
                source(r),
            )
            for r in sorted(routes, key=lambda x: bool(hits and x["route"] in hits))
        ],
    )
    queue = table(
        ["方法", "条件中引用的成员", "分支结果", "源码定位"],
        [
            (
                esc(r["owner"] + "." + r["method"]),
                esc(", ".join(r["values"][0].split(","))),
                esc(r["values"][1]),
                source(r),
            )
            for r in pending
        ],
    )
    refs = table(
        ["来源", "目标", "依据"],
        [(esc(e["source"]), esc(e["target"]), e["basis"]) for e in load(folder, "relationships")],
    )
    links = " · ".join(f'<a href="{p.name}">{p.stem}</a>' for p in sorted(folder.glob("*.json")))
    stat = f"{len(hits)} / {len(found)}" if hits is not None else "未统计"
    page = f"""<!doctype html><html lang="zh"><meta charset="utf-8"><title>Star · 业务分析</title>
    <style>body{{font:15px/1.65 system-ui;margin:3% auto;max-width:1250px;color:#19334a;padding:1em}}a{{color:#0763bc}}table{{width:100%;table-layout:fixed;border-collapse:collapse}}td,th{{overflow-wrap:anywhere;padding:10px;vertical-align:top;text-align:left;border-bottom:1px solid #dae4ed}}th{{background:#eef4fc}}summary{{font-size:20px;cursor:pointer;padding:16px 0}}h1{{line-height:1.2}}</style>
    <a href="../index.html">← 本次报告</a><h1>{esc(info["repository"])} · 业务分析</h1>
    <p>{esc(info["commit"])}　{esc(info["status"])}</p><h2>规则关联用例通过 {summary["passed"]} / {len(rows)}　　接口调用 {stat}　　数据表 {summary["tables"]}</h2>
    <p>{esc(" ".join(summary["notes"]))}</p>
    <p>控制器清单外观察到的调用　{esc("、".join(extra) or "无记录")}</p>
    <p>只核验人工复核过的规则映射，源码候选需另行确认。通过代表关联测试的断言成立，不能证明分支已执行。</p>{rules_table}
    <details><summary>Spring 接口清单 · {len(routes)} 条映射</summary><p>按请求方法和规范化路径去重。仅计入可静态识别的方法和路径，排除不限方法与动态路径。仅统计框架 HTTP 客户端收到响应的调用，浏览器及外部流量未记录。未观察到调用的接口排在前面。</p>{api_table}</details>
    <details><summary>待审阅的条件分支 · {len(pending)} 条</summary><p>这里只提取了有返回或抛出异常的条件分支。候选可能重复，也可能与业务无关，不能直接计为漏测规则。</p>{queue}</details>\n    <details><summary>数据关系 · {len(load(folder, "relationships"))} 条</summary>{refs}</details><p>{links}</p></html>"""
    (folder / "index.html").write_text(page, encoding="utf8")
