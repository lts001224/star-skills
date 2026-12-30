"""Standalone document design and existing-environment entry point."""

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design
import github


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--requirements", type=Path, action="append", default=[])
    parser.add_argument("--review", type=Path)
    parser.add_argument("--target")
    parser.add_argument(
        "--auth", choices=["none", "basic", "bearer", "cookie", "api-key"], default="none"
    )
    parser.add_argument("--name", default="")
    parser.add_argument("--output", type=Path, default=Path.home() / "StarQA/Star-Runs")
    args = parser.parse_args()
    if not args.spec and not args.requirements and not args.review:
        parser.error("Provide --spec or --requirements")
    if bool(args.target) != bool(args.review):
        parser.error("Direct execution requires --target and --review")
    if args.auth != "none" and not os.getenv("STAR_AUTH_VALUE"):
        parser.error("Missing STAR_AUTH_VALUE")
    out = args.output.resolve()
    out.mkdir(exist_ok=True, parents=True)
    work = Path(tempfile.mkdtemp(prefix="design-", dir=out))
    start = time.monotonic()
    info = dict(repository="Star QA · 文档接入", phase="import", status="error")
    code = 3
    try:
        ops = design.operations(design.load(args.spec)) if args.spec else []
        if args.review and not args.spec:
            selected = {}
            for c in design.load(args.review)["cases"]:
                op = selected.setdefault(
                    c["operation"],
                    dict(operation=c["operation"], fields=[], responses={}, priority="P1"),
                )
                op["responses"][str(c["status"])] = dict(type=None, required=[])
            ops = list(selected.values())
            info["contract_source"] = "manual review"
        req = [row for path in args.requirements for row in design.requirements(path)]
        design.report(work / "design", ops, req, [])
        info.update(operations=len(ops), requirements=len(req))
        if args.target:
            qa = work / "qa"
            github.scaffold(qa)
            info["generated"] = design.attach(
                work, ops, design.load(args.review), auth=args.auth, header=args.name
            )
            manifest = design.load(qa / "star-test.json")
            manifest["isolation"] = "read-only"
            github.dump(qa / "star-test.json", manifest)
            os.environ["STAR_TARGET"] = args.target
            info.update(adapter="reviewed GET", phase="prepare")
            code = github.run(work, info, direct=True)
        else:
            code = 0
            info.update(status="analyzed", message="仅完成设计，未发出请求。")
    except Exception as exc:
        info.update(status="error", message=type(exc).__name__ + " · " + str(exc)[:180])
    finally:
        info["elapsed"] = round(time.monotonic() - start, 2)
        github.report(work, info)
        print(
            json.dumps(
                dict(
                    status=info["status"],
                    report=str(work / "index.html"),
                    operations=info.get("operations"),
                    message=info.get("message"),
                )
            )
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
