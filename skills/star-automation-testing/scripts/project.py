"""Local, offline index for reviewed module knowledge. Never imports project code."""

import argparse
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
impact = runpy.run_path(str(here / "impact.py"))
review = runpy.run_path(str(here / "cases.py"))["review"]
require = impact["require"]


def path(root, name):
    p = (root / name).resolve()
    require(
        p.is_relative_to(root) and not Path(name).is_absolute(), f"Outside root: {name}"
    )
    return p


def read(p):
    return json.loads(p.read_text("utf-8-sig"))


def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=p.parent, encoding="utf8", delete=False
    ) as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    try:
        os.replace(f.name, p)
    finally:
        Path(f.name).unlink(missing_ok=True)


def digest(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def file_hash(p):
    require(p.is_file(), f"Missing file: {p}")
    return hashlib.sha256(p.read_bytes()).hexdigest()


def mapping(root):
    p = path(root, "impact-rules.json")
    rows = read(p)["rules"] if p.exists() else []
    rules = {r["id"]: r for r in rows}
    require(len(rows) == len(rules), "Duplicate rule")
    return rules


def name_ok(name):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name), "Invalid module ID")
    return name


def init(root, repo, folder, rules):
    require(not folder.exists(), ".star exists; edit project.json instead")
    require(repo.is_dir(), "Missing source")
    groups = {}
    for rid in rules:
        key = name_ok(rid.split("-")[0].lower())
        groups.setdefault(key, []).append(rid)
    modules = {}
    for key, ids in (groups or {"core": []}).items():
        modules[key] = {
            "rules": ids,
            "depends": [],
            "source": [],
            "qa": [],
            "summary": "",
            "pending": [],
        }
    folder.mkdir()
    (folder / ".gitignore").write_text("*\n", encoding="utf8")
    write(
        folder / "project.json",
        {
            "schema": 1,
            "name": root.name,
            "repo": str(repo),
            "architecture": "",
            "modules": modules,
        },
    )
    return {"draft": str(folder / "project.json"), "modules": list(modules)}


def graph(modules, rules):
    owners = {}
    for name, mod in modules.items():
        name_ok(name)
        for rid in mod["rules"]:
            require(
                rid in rules and rid not in owners, f"Unknown or repeated rule: {rid}"
            )
            owners[rid] = name
    require(
        set(owners) == set(rules),
        f"Assign new rules: {sorted(set(rules) - set(owners))}",
    )
    edges = {}
    for name, mod in modules.items():
        deps = set(mod.get("depends", []))
        for rid in mod["rules"]:
            for dep in rules[rid].get("depends_on", []):
                require(dep in owners, f"Unknown dependency: {dep}")
                if owners[dep] != name:
                    deps.add(owners[dep])
        require(deps <= modules.keys(), f"Unknown module dependency: {name}")
        edges[name] = sorted(deps)
    return edges


def closure(edges, key):
    require(key in edges, f"Unknown module: {key}")
    seen = set()
    todo = [key]
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x)
            todo.extend(edges[x])
    return sorted(seen)


def collect(root, repo, mod, rules, cache):
    hashes = {
        "engine": digest(
            [file_hash(here / f) for f in ("project.py", "cases.py", "impact.py")]
        )
    }
    refs = [rules[r] for r in mod["rules"]]
    hashes["rules"] = digest(refs)
    hashes["module"] = digest(mod)
    for f in set(mod.get("source", [])).union(*(r["files"] for r in refs)):
        hashes["src:" + f] = file_hash(path(repo, f))
    for f in mod.get("qa", []):
        hashes["qa:" + f] = file_hash(path(root, f))
    nodes = {node for r in refs for node in r["tests"]}
    rows = []
    issues = []
    if mod.get("history"):
        hashes["history"] = file_hash(path(root, mod["history"]))
    if mod.get("cases"):
        p = path(root, mod["cases"])
        hashes["design"] = file_hash(p)
    nodes.update(
        node for link in mod.get("links", {}).values() for node in link["tests"]
    )
    for node in sorted(nodes):
        f = node.split("::")[0]
        hashes["test:" + f] = file_hash(path(root, f))
    require(len(hashes) > 3, "No inputs; register source, qa or cases")
    if cache.get("local") == hashes:
        return hashes, cache["trace"], cache["issues"]
    if mod.get("cases"):
        report, reqs, design, cases = review(read(p))
        issues = report["issues"]
        links = mod.get("links", {})
        require(
            links.keys() <= cases.keys(),
            f"Orphan links: {sorted(links.keys() - cases.keys())}",
        )
        for cid, c in cases.items():
            r = design[c["rule"]]
            link = links.get(cid, {})
            tests = link.get("tests", [])
            if cid in links:
                require(
                    (not link.get("impact") or link["impact"] in mod["rules"])
                    and tests
                    and link["scope"].strip(),
                    f"Incomplete link: {cid}",
                )
                require(len(set(tests)) == len(tests), f"Duplicate node: {cid}")
                nodes.update(tests)
            rows.append(
                {
                    "requirement": reqs[r["req"]]["text"],
                    "req": r["req"],
                    "rule": c["rule"],
                    "case": cid,
                    "point": c["point"],
                    "impact": link.get("impact"),
                    "outside_plan": sorted(
                        set(tests) - set(rules[link["impact"]]["tests"])
                    )
                    if link.get("impact")
                    else tests,
                    "tests": tests,
                    "scope": link.get("scope", "未关联"),
                }
            )
    else:
        require(not mod.get("links"), "Links without cases")
    for node in sorted(nodes):
        require(impact["exists"](root, node), f"Missing test: {node}")
    return hashes, rows, issues


def run(args):
    root = args.root.resolve()
    require(root.is_dir(), "Missing QA project")
    folder = path(root, ".star")
    require(folder == root / ".star", "Unexpected .star redirect")
    if args.action == "init":
        rules = mapping(root)
        require(args.repo is not None, "init requires --repo")
        return init(root, args.repo.resolve(), folder, rules), 0
    cfg = read(path(folder, "project.json"))
    require(cfg["schema"] == 1, "Unknown schema")
    modules = cfg["modules"]
    if args.action == "list":
        return {"project": cfg["name"], "modules": list(modules)}, 0
    rules = mapping(root)
    edges = graph(modules, rules)
    selected = closure(edges, args.module) if args.module else sorted(modules)
    repo = Path(cfg["repo"]).resolve()
    require(repo.is_dir(), "Source unavailable")
    head = impact["resolve"](repo, "HEAD") if (repo / ".git").exists() else None
    base = path(folder, "baseline.json")
    if head and (root / "impact-rules.json").exists():
        source = read(root / "impact-rules.json").get("source")
        if source:
            require(
                source
                in impact["git"](
                    repo, "rev-list", "--max-parents=0", head
                ).splitlines(),
                "Wrong source repository",
            )
    saved = read(base) if base.exists() else {}
    loaded = {
        k: collect(root, repo, modules[k], rules, saved.get(k, {})) for k in selected
    }
    known = {f for mod in modules.values() for f in mod.get("source", [])}
    known.update(f for r in rules.values() for f in r["files"])
    if repo == root:
        for mod in modules.values():
            known.update(mod.get("qa", []))
            known.update(mod[k] for k in ("cases", "history") if mod.get(k))
            known.update(
                n.split("::")[0]
                for x in mod.get("links", {}).values()
                for n in x["tests"]
            )
        known.update(n.split("::")[0] for r in rules.values() for n in r["tests"])
        known.add("impact-rules.json")
    unregistered = {}

    def extra(commit):
        if commit not in unregistered:
            require(re.fullmatch(r"[a-f0-9]{40,64}", commit), "Invalid baseline commit")
            changed = impact["git"](
                repo,
                "diff",
                "--no-ext-diff",
                "--no-renames",
                "--name-only",
                "-z",
                commit,
                "--",
            )
            added = impact["git"](
                repo, "ls-files", "--others", "--exclude-standard", "-z"
            )
            unregistered[commit] = sorted(
                set((changed + added).split("\0")) - known - {""}
            )
        return unregistered[commit]

    snapshots = {}
    output = {}
    for k in selected:
        inputs = {"project": digest([cfg["name"], cfg["architecture"], str(repo)])}
        for dep in closure(edges, k):
            inputs.update({dep + "/" + f: h for f, h in loaded[dep][0].items()})
        _, rows, issues = loaded[k]
        m = modules[k]
        old = saved.get(k, {})
        before = old.get("inputs", {})
        outside = extra(old.get("head") or head) if head else []
        diff = sorted(
            f for f in before.keys() | inputs.keys() if before.get(f) != inputs.get(f)
        )
        snapshots[k] = {
            "local": loaded[k][0],
            "inputs": inputs,
            "head": head,
            "trace": rows,
            "issues": issues,
        }
        out = {
            "state": "new" if not old else "stale" if diff or outside else "reuse",
            "summary": m["summary"],
            "pending": m["pending"],
            "rules": m["rules"],
            "cases": len(rows),
            "linked": sum(bool(r["tests"]) for r in rows),
            "issues": len(issues),
        }
        if outside:
            out["unregistered"] = outside[:5]
            out["unregistered_count"] = len(outside)
        if diff and old:
            out["changed"] = diff[:10]
            out["change_count"] = len(diff)
            out["previous_head"] = old.get("head")
        output[k] = out
    token = digest([snapshots, output])
    stale = any(m["state"] != "reuse" for m in output.values())
    result = {
        "project": cfg["name"],
        "architecture": cfg["architecture"],
        "head": head,
        "modules": output,
    }
    if args.action == "accept":
        require(
            not head or not extra(head),
            "Register or review uncommitted source outside the index first",
        )
        require(
            args.token == token, "Inputs changed or scope differs; review context again"
        )
        write(base, {**saved, **snapshots})
        return {"saved": selected, "head": head}, 0
    if stale:
        result["review_token"] = token
    if args.action == "trace":
        require(args.module, "trace requires --module")
        rows = loaded[args.module][1]
        if args.id:
            rows = [
                r
                for r in rows
                if args.id in (r["case"], r["req"], r["rule"], r["impact"])
                or args.id in r["tests"]
            ]
            require(rows, "No matching link")
        report = args.report
        if not report and modules[args.module].get("history"):
            report = path(root, modules[args.module]["history"])
        if report:
            history = read(report)
            require(history["project"] == cfg["name"], "Wrong historical project")
            clean = head and not impact["git"](
                repo, "status", "--porcelain", "--untracked-files=normal"
            )
            for row in rows:
                row["historical"] = {}
                for node in row["tests"]:
                    f = node.split("::")[0]
                    matched = (
                        clean
                        and head == history["target"]
                        and not stale
                        and history["test_hashes"].get(f)
                        == loaded[args.module][0]["test:" + f]
                    )
                    row["historical"][node] = (
                        [r["status"] for r in history["observed"].get(node, [])]
                        if matched
                        else None
                    )
        result["trace"] = rows
        result["issues"] = loaded[args.module][2]
    return result, int(stale)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["init", "list", "context", "accept", "trace"])
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--repo", type=Path)
    p.add_argument("--module")
    p.add_argument("--token")
    p.add_argument("--id")
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    try:
        result, status = run(args)
        print(json.dumps(result, ensure_ascii=False))
        return status
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        AttributeError,
        SyntaxError,
        subprocess.CalledProcessError,
    ) as e:
        print(f"Blocked: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
