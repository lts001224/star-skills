"""Skill front end. Only the run command starts a project test suite."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
COUNTS = ("total", "passed", "failed", "errors", "skipped")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict) and data.get("schema_version") == 1, "Unsupported JSON format")
    return data


def initialize(root):
    root.mkdir(parents=True, exist_ok=True)
    require(not any(root.iterdir()), "init requires an empty directory")
    (wheel,) = ASSETS.glob("star_test_framework-2.1.0-*.whl")
    (root / "vendor").mkdir()
    (root / "tests").mkdir()
    shutil.copyfile(wheel, root / "vendor" / wheel.name)
    shutil.copyfile(ASSETS / "test_catalog.py", root / "tests/test_catalog.py")
    (root / "requirements.txt").write_text(f"./vendor/{wheel.name}\n", encoding="utf-8")
    (root / ".gitignore").write_text(
        ".venv/\nreports/\n.env\n__pycache__/\n.pytest_cache/\n", encoding="utf-8"
    )
    manifest = dict(
        schema_version=1,
        project=root.name,
        runner="pytest",
        isolation="ephemeral",
        profiles={"full": ["-q"]},
    )
    (root / "star-test.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def inspect(root):
    if not (root / "star-test.json").is_file():
        if not root.exists() or (root.is_dir() and not any(root.iterdir())):
            raise ValueError("Empty target. Use init to create a standalone example.")
        raise ValueError("No star-test.json. Check the project root or see references/onboarding.md.")
    data = read(root / "star-test.json")
    require(data.get("runner") in ("pytest", "project"), "Unknown runner")
    require(
        data.get("isolation") in ("ephemeral", "managed", "read-only"), "Missing isolation mode"
    )
    require(
        isinstance(data.get("project"), str) and data["project"].strip(), "Missing project name"
    )
    profiles = data.get("profiles")
    require(isinstance(profiles, dict) and profiles, "Missing profiles")
    for name, args in profiles.items():
        require(
            name and isinstance(args, list) and all(isinstance(v, str) for v in args),
            "Invalid profile",
        )
    return {k: data[k] for k in ("schema_version", "project", "runner", "isolation", "profiles")}


def summary(root, previous=None):
    data = read(root / "reports/summary.json")
    require(data.get("run_id") and data["run_id"] != previous, "No fresh test result")
    if data.get("status") in ("running", "error"):
        return data, 3
    tests = data.get("tests")
    require(
        isinstance(tests, dict)
        and all(type(tests.get(k)) is int and tests[k] >= 0 for k in COUNTS),
        "Missing test counts",
    )
    counts = dict.fromkeys(COUNTS, 0)
    xml = ET.parse(root / "reports/junit.xml")
    for case in xml.iter("testcase"):
        counts["total"] += 1
        kind = next(
            (
                label
                for tag, label in (
                    ("error", "errors"),
                    ("failure", "failed"),
                    ("skipped", "skipped"),
                )
                if case.find(tag) is not None
            ),
            "passed",
        )
        counts[kind] += 1
    require(all(counts[k] == tests[k] for k in COUNTS), "JUnit and summary disagree")
    code = data.get("exit_code")
    require(type(code) is int, "Missing framework exit code")
    if code == 0:
        require(
            data.get("status") == "passed"
            and data.get("pytest_exit_code") == 0
            and counts["passed"] > 0
            and not counts["failed"]
            and not counts["errors"],
            "Invalid passing result",
        )
    return data, code


def select_args(profiles, profile, layer):
    require(profile in profiles, "Unknown profile; inspect the manifest first")
    if not layer:
        return profiles[profile]
    require(
        (profile == "smoke" and layer in ("api", "ui", "e2e"))
        or (profile == "e2e" and layer in ("api", "ui")),
        "Use smoke with api/ui/e2e or e2e with api/ui",
    )
    for marker in (profile, layer):
        require(
            profiles.get(marker) == ["-m", marker],
            f"Expected a simple -m {marker} profile; cannot safely combine custom arguments",
        )
    expression = f"{profile} and {layer}"
    if layer == "api":
        expression += " and not ui"
    return ["-m", expression]


def execute(options, *, selected_nodes=None):
    root = options.root.resolve()
    action = options.command
    if options.layer:
        require(action in ("plan", "run"), "--layer only applies to plan and run")
    if action == "init":
        return initialize(root), 0
    if action == "summary":
        return summary(root)
    manifest = inspect(root)
    if action == "inspect":
        return manifest, 0
    python = options.python or root / ".venv" / (
        "Scripts/python.exe" if os.name == "nt" else "bin/python"
    )
    require(
        python.is_file(), "Missing project interpreter. Select --python or install a project .venv"
    )
    # Do not resolve symlinks on Unix: the path determines the virtual environment.
    base = [str(python.absolute()), "-I", "-X", "utf8"]
    if action == "doctor":
        probe = subprocess.run(
            [*base, "-m", "star_test", "doctor"], cwd=root, stdout=subprocess.PIPE
        )
        require(probe.returncode == 0, "Install Star Test Framework in this interpreter")
        return json.loads(probe.stdout), 0
    if selected_nodes is not None:
        require(selected_nodes and not options.layer, "Invalid incremental selection")
        require(manifest["isolation"] == "ephemeral", "Impact runs require ephemeral isolation")
        args = selected_nodes
        selection = {"profile": "impact", "nodes": args}
    else:
        args = select_args(manifest["profiles"], options.profile, options.layer)
        selection = {"profile": options.profile}
    if options.layer:
        selection.update(layer=options.layer, marker=args[1])
    if manifest["runner"] == "project":
        adapter = (root / options.adapter).resolve()
        require(
            adapter.is_relative_to(root) and adapter.is_file() and adapter.suffix == ".py",
            "Missing in-project adapter",
        )
        command = [*base, str(adapter), *args]
    else:
        command = [*base, "-m", "star_test", "run", "--", *args]
    if action == "plan":
        return dict(
            project=manifest["project"],
            **selection,
            command=command,
            isolation=manifest["isolation"],
            cwd=str(root),
        ), 0
    require(
        manifest["isolation"] == "ephemeral" or options.confirmed_target,
        "Check target and write permissions first",
    )
    path = root / "reports/summary.json"
    previous = read(path).get("run_id") if path.exists() else None
    proc = subprocess.run(command, cwd=root, stdout=sys.stderr)
    require(path.is_file(), "Runner did not generate a summary")
    data, code = summary(root, previous)
    data.update(project=manifest["project"], **selection, process_exit_code=proc.returncode)
    if proc.returncode != code:
        data.update(status="error", error="Process and report exit codes disagree")
        return data, 3
    return data, code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("init", "inspect", "plan", "doctor", "run", "summary"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--profile", default="full")
    parser.add_argument("--layer", choices=("api", "ui", "e2e"), help="Narrow smoke or e2e")
    parser.add_argument("--python", type=Path)
    parser.add_argument("--adapter", default="scripts/run_local.py")
    parser.add_argument("--confirmed-target", action="store_true")
    try:
        data, code = execute(parser.parse_args())
    except (OSError, ValueError, ET.ParseError) as exc:
        data, code = {"status": "error", "error": str(exc)}, 3
    print(json.dumps(data, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
