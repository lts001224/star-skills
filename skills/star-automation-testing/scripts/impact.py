"""Map committed changes to reviewed rules and run exact pytest functions."""

import argparse
import ast
import json
import re
import runpy
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

star = runpy.run_path(str(Path(__file__).with_name("star.py")))
require = star["require"]
quality = runpy.run_path(str(Path(__file__).with_name("quality.py")))


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], encoding="utf8"
    ).strip("\n")


def resolve(repo, ref):
    return git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")


def exists(root, node):
    require(
        re.fullmatch(r"(?:\w+/)*test_\w+\.py::test_\w+", node), f"Invalid node: {node}"
    )
    path, name = node.split("::")
    file = (root / path).resolve()
    require(file.is_relative_to(root), "Test outside project")
    return file.is_file() and any(
        isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == name
        for f in ast.parse(file.read_bytes()).body
    )


def review_changes(repo, base, target):
    """Surface added decisions only. Never treat a keyword as an assertion."""
    diff = git(
        repo,
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "-U0",
        base,
        target,
        "--",
        "*.java",
        "*.js",
        "*.ts",
        "*.py",
    )
    hints = [
        (
            r"redirect|login|401|403|permission|role|auth",
            "角色与访问",
            "核对不同角色、登录过期及拒绝后的数据状态",
        ),
        (
            r"stock|quantity|limit|Math[.](min|max)",
            "边界与数量",
            "核对上下界、相邻值和持久化结果",
        ),
        (
            r"status|state|disabled|cartCount",
            "状态变化",
            "核对重复操作、失败恢复和状态一致性",
        ),
        (
            r"empty|fallback|error|resultCode|hasText",
            "异常与空值",
            "核对空数据和异常响应的用户可见结果",
        ),
    ]
    result = []
    path = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path = None
        elif path is None and line.startswith("+++ b/"):
            path = line[6:]
        elif path and line.startswith("@@ "):
            pos = int(re.search(r"\+(\d+)", line)[1])
        elif path and line.startswith("+"):
            code = line[1:].strip()
            if re.search(
                r"\bif\b|Math[.](min|max)|\.disabled\s*=|\bcase\b", code
            ) and not code.startswith(("//", "*", "#")):
                for pattern, kind, check in hints:
                    if re.search(pattern, code, re.IGNORECASE):
                        result.append(
                            {"file": path, "line": pos, "kind": kind, "check": check}
                        )
                        break
            pos += 1
        elif path and line.startswith(" "):
            pos += 1
    return result


def plan(repo, root, base, target, mapping):
    base, target = resolve(repo, base), resolve(repo, target)
    changed = set(
        git(
            repo, "diff", "--no-renames", "--name-only", "-z", base, target, "--"
        ).split("\0")
    ) - {""}
    require(
        mapping["project"] == star["inspect"](root)["project"], "Wrong test project"
    )
    require(
        mapping["source"]
        == git(repo, "rev-list", "--max-parents=0", target).splitlines()[0],
        "Wrong source repository",
    )
    chosen = quality["scope"](mapping["rules"], changed)
    rules, matched, nodes, ids = [], set(), set(), set()
    for r in mapping["rules"]:
        require(
            r["id"] and r["id"] not in ids and r["priority"] in ("P0", "P1", "P2"),
            "Invalid rule",
        )
        ids.add(r["id"])
        require(
            isinstance(r["files"], list) and isinstance(r["tests"], list),
            "Expected lists",
        )
        files = sorted(changed.intersection(r["files"]))
        if r["id"] not in chosen:
            continue
        matched.update(files)
        anchor = r["anchor"]
        require(
            anchor["file"] in r["files"] and anchor["text"].strip(), "Missing evidence"
        )
        spec = target + ":" + anchor["file"]
        lines = (
            git(repo, "show", spec).splitlines()
            if not subprocess.run(
                ["git", "-C", str(repo), "cat-file", "-e", spec],
                stderr=subprocess.DEVNULL,
                check=False,
            ).returncode
            else []
        )
        hits = [i for i, line in enumerate(lines, 1) if anchor["text"] in line]
        missing = [n for n in r["tests"] if not exists(root, n)]
        available = sorted(set(r["tests"]) - set(missing))
        issues = []
        if len(hits) != 1:
            issues.append("源码证据缺失或不唯一，重新评审")
            available = []
        if missing or not r["tests"]:
            issues.append("缺少测试函数")
        nodes.update(available)
        rules.append(
            dict(
                r,
                changed=files,
                via=chosen[r["id"]],
                lines=hits,
                selected=available,
                missing=missing,
                issues=issues,
            )
        )
    return {
        "project": mapping["project"],
        "source": mapping["source"],
        "base": base,
        "target": target,
        "changed": sorted(changed),
        "review": review_changes(repo, base, target),
        "unmapped": sorted(changed - matched),
        "rules": sorted(rules, key=lambda r: r["priority"]),
        "nodes": sorted(nodes),
    }


def reconcile(report, xml):
    observed = {node: [] for node in report["nodes"]}
    lookup = {n.replace(".py::", ".").replace("/", "."): n for n in observed}
    for case in ET.parse(xml).iter("testcase"):
        name = case.get("name", "")
        node = lookup.get(case.get("classname", "") + "." + name.split("[")[0])
        require(node is not None, f"Unexpected result: {name}")
        state = next(
            (k for k in ("error", "failure", "skipped") if case.find(k) is not None),
            "passed",
        )
        observed[node].append({"name": name, "status": state})
    report["observed"] = observed
    for r in report["rules"]:
        for n in r["selected"]:
            if not observed[n] or any(c["status"] != "passed" for c in observed[n]):
                r["issues"].append("缺少通过证据 " + n)
        if report["result"]["status"] != "passed":
            r["issues"].append("本轮未整体通过，需复核")


def publish(report, out):
    gaps = [
        {
            "id": r["id"],
            "priority": r["priority"],
            "rule": r["rule"],
            "issues": r["issues"],
            "design": r["design"],
        }
        for r in report["rules"]
        if r["issues"]
    ]
    report["gaps"] = gaps
    report["mapped_checks_passed"] = (
        bool(report["rules"])
        and not (gaps or report["unmapped"])
        and "observed" in report
    )
    lines = [
        "# 变更回归",
        "",
        report["base"][:8] + " → " + report["target"][:8],
        "",
        "未映射文件：" + (", ".join(report["unmapped"]) or "无"),
        "",
    ]
    result = report.get("result")
    if result:
        lines.extend(
            [
                f"运行 {result['run_id']} · {result['status']} · {result['tests']['passed']}/{result['tests']['total']} 通过",
                "",
            ]
        )
    for r in report["rules"]:
        lines.extend(
            [
                f"## {r['priority']} · {r['id']} · {r['rule']}",
                "",
                f"证据 {r['anchor']['file']} {r['lines']}",
                "",
            ]
        )
        for n in r["selected"]:
            lines.append(
                f"- `{n}` "
                + ", ".join(
                    c["name"] + " " + c["status"]
                    for c in report.get("observed", {}).get(n, [])
                )
            )
        lines.extend(
            [
                "",
                " / ".join(r["issues"]) or ("关联用例通过" if result else "待执行"),
                "",
            ]
        )
        if r["issues"]:
            lines.extend(["补测建议：" + r["design"], ""])
    lines.extend(["## 变更新增条件（启发式，待人工评审，不计入通过率）", ""])
    for item in report["review"]:
        lines.append(
            f"- {item['kind']} · `{item['file']}:{item['line']}` · {item['check']}"
        )
    report["quality"] = quality["render"](report, out)
    (out / "impact.md").write_text("\n".join(lines), encoding="utf8")
    (out / "impact.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["plan", "run"])
    for key in ("repo", "root", "mapping", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--previous", type=Path)
    p.add_argument("--built-commit")
    p.add_argument("--python", type=Path)
    p.set_defaults(adapter="scripts/run_local.py", layer=None, confirmed_target=False)
    a = p.parse_args()
    a.root = a.root.resolve()
    mapping = json.loads(a.mapping.read_text("utf-8-sig"))
    previous = json.loads(a.previous.read_text("utf-8-sig")) if a.previous else None
    report = plan(a.repo, a.root, a.base, a.target, mapping)
    report["delta"] = quality["knowledge"](mapping, previous)
    report["test_hashes"] = quality["evidence"](a.root, report["nodes"])
    a.output.mkdir(parents=True)
    (a.output / "knowledge.json").write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf8"
    )
    publish(report, a.output)
    if a.command == "run":
        require(
            a.built_commit == report["target"],
            "Provide the verified build's full commit",
        )
        require(report["nodes"], "No mapped tests; see plan")
        result, code = star["execute"](a, selected_nodes=report["nodes"])
        require(
            result.get("tests") and result.get("status") in ("passed", "failed"),
            "Invalid run; inspect runner logs",
        )
        require(
            report["test_hashes"] == quality["evidence"](a.root, report["nodes"]),
            "Test file changed during execution",
        )
        report["result"] = result
        reconcile(report, a.root / "reports/junit.xml")
        publish(report, a.output)
        if code:
            return code
        if not report["mapped_checks_passed"] or report["quality"]["verdict"] == "阻塞":
            return 4
    print(a.output / "impact.md")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        SyntaxError,
        subprocess.CalledProcessError,
        ET.ParseError,
    ) as e:
        sys.exit(str(e))
