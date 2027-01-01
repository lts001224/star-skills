"""Choose project memory scope before design. Intent comes from the user's request."""

import argparse
import json
import runpy
import subprocess
import sys
from pathlib import Path

project = runpy.run_path(str(Path(__file__).with_name("project.py")))
require = project["require"]
read = project["read"]
path = project["path"]


def merge(root, mod, args):
    """Merge only supplied rows, keeping the original edition intact."""
    require(
        mod.get("cases") and args.cases,
        "Delta requires an existing design and --cases NEW",
    )
    data = read(path(root, mod["cases"]))
    delta = read(path(root, args.delta))
    allowed = {"requirements", "rules", "cases", "questions"}
    require(
        isinstance(delta, dict) and delta and delta.keys() <= allowed,
        "Unknown delta fields",
    )
    for field, updates in delta.items():
        require(isinstance(updates, list), "Expected array")
        if field == "questions":
            for q in updates:
                if q not in data.setdefault(field, []):
                    data[field].append(q)
            continue
        index = {row["id"]: row for row in data[field]}
        ids = set()
        for row in updates:
            key = row["id"]
            require(key not in ids, f"Repeated ID: {key}")
            ids.add(key)
            index[key] = {**index.get(key, {}), **row}
        data[field] = list(index.values())
    project["review"](data)
    return data


def lineage(reviewed, cid):
    _, requirements, rules, cases = reviewed
    case = cases[cid]
    rule = rules[case["rule"]]
    return case, rule, requirements[rule["req"]]


def record(root, cfg, key, args):
    """Register a reviewed, complete module edition without replacing unrelated assets."""
    modules = cfg["modules"]
    rules = project["mapping"](root)
    mod = modules.setdefault(
        key,
        {
            "rules": [],
            "depends": [],
            "source": [],
            "qa": [],
            "summary": "",
            "pending": [],
        },
    )
    if args.document:
        for name in args.document:
            require(path(root, name).is_file(), "Missing requirement document")
            if name not in mod["qa"]:
                mod["qa"].append(name)
    merged = merge(root, mod, args) if args.delta else None
    if args.cases:
        new = path(root, args.cases)
        if mod.get("cases"):
            old = path(root, mod["cases"])
            previous = project["review"](read(old))
            current = project["review"](merged if merged else read(new))
            for i in (1, 2, 3):
                require(
                    previous[i].keys() <= current[i].keys(),
                    "Partial edition or removed IDs; merge and review before recording",
                )
            for cid in mod.get("links", {}):
                require(
                    lineage(previous, cid) == lineage(current, cid),
                    f"Review changed linked case before remapping: {cid}",
                )
        mod["cases"] = args.cases
    if args.summary is not None:
        require(args.summary.strip(), "Empty summary")
        mod["summary"] = args.summary
    if args.pending is not None:
        mod["pending"] = args.pending
    project["graph"](modules, rules)
    if merged:
        new.parent.mkdir(parents=True, exist_ok=True)
        with new.open("x", encoding="utf8") as stream:
            json.dump(merged, stream, ensure_ascii=False, indent=2)
    project["collect"](root, Path(cfg["repo"]).resolve(), mod, rules, {})


def route(args):
    if args.intent == "temporary":
        return {"mode": "temporary"}
    if not args.root:
        if args.intent == "long":
            raise ValueError("Choose a dedicated QA root for a long-term project")
        return {"mode": "ask"}
    root = args.root.resolve()
    folder = path(root, ".star")
    require(folder == root / ".star", "Unexpected .star redirect")
    config = path(folder, "project.json")
    require(config == folder / "project.json", "Unexpected index redirect")
    created = False
    if not config.is_file():
        require(
            not folder.exists(), "Incomplete .star; recover the existing index first"
        )
        if args.intent != "long":
            return {"mode": "ask"}
        repo = args.repo.resolve() if args.repo else root
        require(not args.repo or repo.is_dir(), "Missing source")
        require(
            root != Path.home() and root.parent != root, "Use a dedicated QA directory"
        )
        root.mkdir(parents=True, exist_ok=True)
        project["init"](root, repo, folder, project["mapping"](root))
        created = True
    cfg = read(config)
    require(cfg["schema"] == 1, "Unknown schema")
    repo = Path(cfg["repo"]).resolve()
    require(
        repo.is_dir() and (not args.repo or args.repo.resolve() == repo),
        "Wrong or missing source",
    )
    modules = cfg["modules"]
    key = args.module
    if not key and len(modules) == 1:
        key = next(iter(modules))
    if not key:
        require(not args.record, "Choose one module to record")
        return {"mode": "created" if created else "select", "modules": list(modules)}
    project["name_ok"](key)
    if (
        created
        and list(modules) == ["core"]
        and not modules["core"]["rules"]
        and key != "core"
    ):
        modules[key] = modules.pop("core")
        project["write"](config, cfg)
    if args.record:
        require(
            args.cases or args.document or args.summary or args.pending is not None,
            "No changes supplied",
        )
        before = project["digest"](cfg)
        record(root, cfg, key, args)
        if project["digest"](cfg) != before:
            require(
                project["digest"](read(config)) == before, "Index changed; reload first"
            )
            project["write"](config, cfg)
    if key not in modules:
        return {"mode": "select", "modules": list(modules), "unknown": key}
    mod = modules[key]
    if not any(mod.get(k) for k in ("cases", "rules", "qa", "source", "history")):
        return {"mode": "created" if created else "draft", "module": key}
    ns = argparse.Namespace(action="context", root=root, module=key)
    result, status = project["run"](ns)
    changed = [k for k, m in result["modules"].items() if m["state"] != "reuse"]
    reply = {
        "mode": "update" if status else "reuse",
        "module": key,
        "modules": result["modules"],
    }
    if mod.get("cases"):
        reply["cases_file"] = mod["cases"]
    if changed:
        reply["review"] = changed
        reply["review_token"] = result["review_token"]
    return reply


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intent", choices=["auto", "long", "temporary"], default="auto")
    p.add_argument("--root", type=Path)
    p.add_argument("--repo", type=Path)
    p.add_argument("--module")
    p.add_argument("--record", action="store_true")
    p.add_argument("--document", action="append")
    p.add_argument("--cases")
    p.add_argument("--delta")
    p.add_argument("--summary")
    p.add_argument("--pending", nargs="*")
    args = p.parse_args()
    if not args.record and (
        args.delta
        or args.document
        or args.cases
        or args.summary
        or args.pending is not None
    ):
        p.error("Use --record to update the module index")
    try:
        print(json.dumps(route(args), ensure_ascii=False, separators=(",", ":")))
        return 0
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
