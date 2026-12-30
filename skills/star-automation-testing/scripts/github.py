"""Star 5.5. GitHub -> pinned source -> generated QA project -> verified reports."""

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

SKILL = Path(__file__).resolve().parents[1]
ASSETS = SKILL / "assets"
sys.path.insert(0, str(SKILL / "scripts"))
import knowledge
import design

TOOL = SKILL / "scripts/star.py"


def repo_id(url):
    match = re.fullmatch(
        r"https://github\.com/([A-Za-z0-9][\w-]{0,38})/([\w.-]{1,104})/?", url, re.ASCII | re.I
    )
    if not match or match[2].removesuffix(".git") in ("", ".", ".."):
        raise ValueError("Expected https://github.com/owner/repository[.git]")
    return match[1] + "/" + match[2].removesuffix(".git")


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cmd(args, cwd, timeout=240):
    p = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=timeout,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0", PYTHONUTF8="1"),
    )
    if p.returncode:
        raise RuntimeError(f"{Path(args[0]).name} exited {p.returncode} during {args[1]}")
    return p.stdout.strip()


def analyze(src):
    markers = {
        "pom.xml": "Maven",
        "build.gradle": "Gradle",
        "build.gradle.kts": "Gradle",
        "package.json": "Node",
        "pyproject.toml": "Python",
        "requirements.txt": "Python",
        "go.mod": "Go",
        "Cargo.toml": "Rust",
        "Dockerfile": "Docker",
        "compose.yaml": "Compose",
        "docker-compose.yml": "Compose",
        "openapi.json": "OpenAPI",
        "openapi.yaml": "OpenAPI",
        "star-test.json": "Star",
    }
    paths = cmd(["git", "ls-files", "-z"], src).split("\0")
    manifests = {name: markers[Path(name).name] for name in paths if Path(name).name in markers}
    stacks = set(manifests.values())
    evidence = []
    for name in paths:
        p = src / name
        if not (
            name in manifests
            or name.endswith(
                (
                    "Controller.java",
                    "main.py",
                    "app.py",
                    "urls.py",
                    "server.js",
                    "app.js",
                    "main.go",
                )
            )
        ):
            continue
        if (
            not p.is_file()
            or p.is_symlink()
            or not p.resolve().is_relative_to(src)
            or p.stat().st_size > 500000
        ):
            continue
        raw = p.read_text(encoding="utf8", errors="replace")
        for key in (
            "spring-boot",
            "fastapi",
            "flask",
            "django",
            "express",
            "vue",
            "react",
            "vite",
            "next",
            "mysql",
            "postgresql",
            "redis",
        ):
            if re.search(r"\b" + key + r"\b", raw, re.I):
                stacks.add(key)
        if re.search(
            r"@(?:GetMapping|RequestMapping)|\.(?:get|route)\(|urlpatterns|HandleFunc\(", raw
        ):
            evidence.append(name)
    sites = [
        prefix
        for prefix in ("", "dist/", "public/", "docs/", "build/")
        if prefix + "index.html" in paths
    ]
    return dict(
        commit=cmd(["git", "rev-parse", "HEAD"], src),
        stack=sorted(stacks),
        manifests=manifests,
        entry_files=evidence[:80],
        site_candidates=sites,
        tracked_files=len(paths),
    )


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.inside = False
        self.links = set()
        self.anchors = set()
        self.dynamic = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.inside = True
        if tag == "base":
            self.dynamic = True
        if tag == "script" and (a.get("src") or "").endswith((".ts", ".jsx", ".tsx", ".vue")):
            self.dynamic = True
        if tag in ("img", "script", "audio", "video") or (
            tag == "link" and a.get("rel") == "stylesheet"
        ):
            self.links.add(a.get("src") or a.get("href") or "")
        if tag == "a" and (a.get("href") or "").startswith("#") and len(a["href"]) > 1:
            self.anchors.add(unquote(a["href"][1:]))

    def handle_endtag(self, tag):
        if tag == "title":
            self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.title += data


def site_cases(site):
    pages = []
    assets = {}
    files = set()
    for page in [site / "index.html", *sorted(site.glob("*.html"))]:
        if page.name in files:
            continue
        if (
            not page.is_file()
            or page.is_symlink()
            or not page.resolve().is_relative_to(site)
            or page.stat().st_size > 2000000
        ):
            return None
        doc = Page()
        doc.feed(page.read_text(encoding="utf-8-sig", errors="replace"))
        if doc.dynamic:
            return None
        files.add(page.name)
        pages.append(
            dict(
                url="/" if page.name == "index.html" else "/" + quote(page.name),
                title=doc.title.strip(),
                anchors=sorted(doc.anchors),
            )
        )
        for link in sorted(doc.links):
            u = urlsplit(link)
            if not u.path or u.netloc or u.scheme:
                continue
            path = (site / unquote(u.path).lstrip("/")).resolve()
            if (
                not path.is_relative_to(site)
                or path == site
                or any(p.startswith(".") or ":" in p for p in path.relative_to(site).parts)
            ):
                return None
            name = path.relative_to(site).as_posix()
            if path.is_file() and path.stat().st_size > 30000000:
                return None
            files.add(name)
            assets[name] = dict(
                url="/" + quote(name), sha256=digest(path) if path.is_file() else None
            )
        if len(pages) >= 20:
            break
    return dict(site=str(site), pages=pages, assets=list(assets.values()), files=sorted(files))


def scaffold(qa):
    qa.mkdir()
    (qa / "tests").mkdir()
    (qa / "vendor").mkdir()
    (wheel,) = ASSETS.glob("star_test_framework-2.1.0-*.whl")
    shutil.copy(wheel, qa / "vendor")
    (qa / "requirements.txt").write_text(f"./vendor/{wheel.name}[html,reports]\n", encoding="utf8")
    (qa / ".gitignore").write_text(
        ".venv/\nreports/\nreport.html\nallure-results/\n__pycache__/\n.env\n", encoding="utf8"
    )
    dump(
        qa / "star-test.json",
        dict(
            schema_version=1,
            project=qa.parent.name,
            runner="pytest",
            isolation="ephemeral",
            profiles={
                "full": [
                    "-q",
                    "--html=report.html",
                    "--self-contained-html",
                    "--alluredir=allure-results",
                    "--clean-alluredir",
                ]
            },
        ),
    )


def confined(base, name):
    location = (base / name).resolve()
    if (
        location == base
        or not location.is_relative_to(base)
        or Path(name).is_absolute()
        or ".." in Path(name).parts
    ):
        raise ValueError("Adapter path outside root")
    return location


def fingerprint(root):
    if root.is_file():
        return digest(root)
    h = hashlib.sha256()
    for file in sorted(root.rglob("*")):
        if file.is_symlink() or not file.resolve().is_relative_to(root):
            raise ValueError("Unexpected linked artifact")
        if file.is_file():
            h.update(
                file.relative_to(root).as_posix().encode()
                + b"\0"
                + hashlib.sha256(file.read_bytes()).digest()
            )
    return h.hexdigest()


def adapter_for(key, projects):
    settings = Path.home() / ".codex/star-qa.json"
    name = (
        json.loads(settings.read_text(encoding="utf-8-sig")).get("adapters")
        if settings.is_file()
        else None
    )
    if not name:
        return None
    registry = confined(projects, name)
    matches = []
    for p in registry.glob("*.json"):
        entry = json.loads(p.read_text(encoding="utf-8-sig"))
        if entry.get("repository", "").lower() == key.lower():
            matches.append(entry)
    if not matches:
        return None
    if len(matches) != 1 or matches[0]["schema"] != 1:
        raise ValueError("Ambiguous or unsupported adapter")
    return matches[0]


def local_adapter(work, info, projects):
    entry = adapter_for(info["repository"], projects)
    if not entry:
        return False
    deps = entry["dependencies"]
    if not deps or deps[0]["commit"] != info["commit"]:
        return False
    origin = confined(projects, entry["suite"])
    if not origin.is_dir():
        return False
    copies = []
    for dep in deps:
        base = confined(projects, dep["root"])
        if not (base / ".git").exists() or cmd(["git", "rev-parse", "HEAD"], base) != dep["commit"]:
            return False
        if cmd(["git", "status", "--porcelain", "--untracked-files=no"], base):
            return False
        for name, checksum in dep["files"].items():
            source = confined(base, name)
            if not source.exists() or fingerprint(source) != checksum:
                return False
            copies.append((source, confined(work, Path(dep["root"]) / name)))
    qa = work / "qa"
    for name in entry["include"]:
        copies.append((confined(origin, name), confined(qa, name)))
    for src, dest in copies:
        dest.parent.mkdir(exist_ok=True, parents=True)
        if src.is_dir():
            shutil.copytree(
                src,
                dest,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", ".env*", "*.log"),
            )
        else:
            shutil.copyfile(src, dest)
    cases = entry.get("contracts", [])
    if cases:
        dump(qa / "cases.json", dict(contracts=cases))
        shutil.copyfile(
            ASSETS / "test_contract.py", confined(qa, entry["tests"]) / "test_generated_contract.py"
        )
    info.update(
        adapter=entry["suite"], artifacts=deps, generated=len(cases), reused_suite=str(origin)
    )
    return True


def prepare(work, info, projects):
    src = work / "source"
    qa = work / "qa"
    scaffold(qa)
    if local_adapter(work, info, projects):
        return True
    if adapter_for(info["repository"], projects):
        info["adaptation_reason"] = (
            "Registered checkout or pinned artifact changed. Rebuild and verify before reuse."
        )
        return False
    candidates = info["site_candidates"]
    if (
        candidates
        and not info["entry_files"]
        and not set(info["stack"]).intersection(
            {"Maven", "Gradle", "Python", "Go", "Rust", "Star", "next", "express"}
        )
    ):
        prefix = candidates[0]
        if "Node" in info["stack"] and prefix not in ("dist/", "build/"):
            return False
        cases = site_cases((src / prefix).resolve())
        if cases:
            dump(qa / "cases.json", cases)
            template = (ASSETS / "test_site.py").read_text(encoding="utf8")
            if not cases["assets"]:
                template = template.split("# ASSET_TESTS")[0]
            (qa / "tests/test_site.py").write_text(template, encoding="utf8")
            info.update(adapter="static-http", generated=len(cases["pages"]) + len(cases["assets"]))
            return True
    return False


def literal_routes(src, info):
    """Extract GET expectations only from literal, parameter-free response handlers."""
    import ast

    cases = []
    for file in info["entry_files"]:
        if not file.endswith(".py"):
            continue
        try:
            tree = ast.parse((src / file).read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeError):
            continue
        for fn in tree.body:
            if (
                not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                or len(fn.body) != 1
                or not isinstance(fn.body[0], ast.Return)
            ):
                continue
            for dec in fn.decorator_list:
                if (
                    not isinstance(dec, ast.Call)
                    or not isinstance(dec.func, ast.Attribute)
                    or dec.func.attr not in ("get", "route")
                    or len(dec.args) != 1
                    or dec.keywords
                ):
                    continue
                try:
                    path = ast.literal_eval(dec.args[0])
                    value = ast.literal_eval(fn.body[0].value)
                except (TypeError, ValueError):
                    continue
                if not isinstance(path, str) or not re.fullmatch(r"/[\w/-]*", path) or "//" in path:
                    continue
                case = dict(path=path, status=200, env="STAR_BASE", source=file)
                if isinstance(value, str) and 0 < len(value) < 200 and "flask" in info["stack"]:
                    case["contains"] = value
                elif (
                    isinstance(value, dict)
                    and value
                    and all(isinstance(k, str) and type(v) in (int, bool) for k, v in value.items())
                ):
                    case["fields"] = value
                else:
                    continue
                cases.append(case)
    return cases


def http_adapter(qa, info):
    manifest = json.loads((qa / "star-test.json").read_text(encoding="utf-8-sig"))
    cases = json.loads((qa / "cases.json").read_text(encoding="utf-8-sig"))
    if not cases["contracts"]:
        raise ValueError("No reviewed contracts")
    manifest["runner"] = "project"
    dump(qa / "star-test.json", manifest)
    dump(qa / "cases.json", cases)
    (qa / "scripts").mkdir(exist_ok=True)
    for template, out in [
        ("test_contract.py", "tests/test_generated_contract.py"),
        ("run_http.py", "scripts/run_local.py"),
    ]:
        if not (qa / out).exists():
            shutil.copyfile(ASSETS / template, qa / out)
    info.update(adapter="reviewed-http", generated=len(cases["contracts"]))


def install(qa):
    py = qa / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if shutil.which("uv"):
        if not py.exists():
            cmd(["uv", "venv", "--python", sys.executable, ".venv"], qa)
        cmd(["uv", "pip", "install", "--python", str(py), "-r", "requirements.txt"], qa)
    else:
        if not py.exists():
            cmd([sys.executable, "-I", "-m", "venv", ".venv"], qa)
        cmd([str(py), "-I", "-m", "pip", "install", "-r", "requirements.txt"], qa)


def run(work, info, *, direct=False):
    qa = work / "qa"
    info["phase"] = "dependencies"
    secret = os.environ.pop("STAR_AUTH_VALUE", None) if direct else None
    try:
        install(qa)
    finally:
        if secret is not None:
            os.environ["STAR_AUTH_VALUE"] = secret
    for action in ["inspect", "doctor", "plan", "run"]:
        info["phase"] = action
        with (work / (action + ".log")).open("wb") as log:
            proc = subprocess.run(
                [sys.executable, "-I", TOOL, action, qa]
                + (["--confirmed-target"] if direct and action == "run" else []),
                cwd=qa,
                stdout=subprocess.PIPE,
                stderr=log,
                env=dict(os.environ, PYTHONUTF8="1"),
            )
        data = json.loads(proc.stdout)
        dump(work / (action + ".json"), data)
        if action != "run" and proc.returncode:
            raise ValueError(data.get("error", action))
    info["result"] = data
    reviewed = qa / "reviewed.json"
    if reviewed.exists() and data.get("status") == "passed":
        names = {
            case.get("name")
            for case in ET.parse(qa / "reports/junit.xml").iter("testcase")
            if not any(case.find(x) is not None for x in ("skipped", "failure", "error"))
        }
        if any(
            "test_reviewed_get[" + case["id"] + "]" not in names
            for case in design.load(reviewed)["cases"]
        ):
            raise ValueError("Reviewed tests missing or skipped in JUnit")
    if not data.get("run_id") or data.get("process_exit_code") != proc.returncode:
        raise ValueError(data.get("error", "Missing fresh verified result"))
    if data.get("status") == "passed" and not (qa / "report.html").is_file():
        raise ValueError("Missing HTML report")
    info.update(status=data["status"], phase="complete")
    return proc.returncode


def report(work, info):
    dump(work / "analysis.json", info)

    def esc(value):
        return html.escape(str(value))

    result = info.get("result", {})
    tests = result.get("tests") or {}
    rows = ""
    xml = work / "qa/reports/junit.xml"
    if result.get("run_id") and xml.exists():
        for case in ET.parse(xml).iter("testcase"):
            state = next(
                (k for k in ("failure", "error", "skipped") if case.find(k) is not None), "passed"
            )
            rows += f"<tr><td>{esc(case.get('name'))}</td><td>{state}</td><td>{esc(case.get('time'))} s</td></tr>"
    links = " · ".join(
        f'<a href="{p}">{label}</a>'
        for p, label in [
            ("analysis.json", "分析记录"),
            ("design/index.html", "需求与测试设计"),
            ("qa/cases.json", "生成用例"),
            ("qa/report.html", "pytest 报告"),
            ("qa/reports/junit.xml", "JUnit"),
        ]
        if (work / p).exists()
    )
    coverage = result.get("routes")
    details = ""
    if coverage:
        details = f"<p>已调用合并清单接口 {coverage['called']} / {coverage['declared']}（仅统计框架 HTTP 客户端）</p><p>未调用 {esc('、'.join(coverage['missing']) or '无')}</p>"
    if (work / "knowledge/index.html").exists():
        details += '<h2><a href="knowledge/index.html">业务规则、源码定位与接口缺口 →</a></h2>'
    text = f"""<!doctype html><html lang="zh"><meta charset="utf-8"><title>Star QA · {esc(info["repository"])}</title>
    <style>body{{font:16px/1.7 system-ui;margin:4% auto;max-width:1000px;color:#183453;padding:1em;overflow-wrap:anywhere}}a{{color:#1167bd}}table{{width:100%;border-collapse:collapse}}td{{padding:8px;border-bottom:1px solid #ddd}}b{{color:#005bb5}}pre{{white-space:pre-wrap}}</style>
    <b>STAR QA　/　5.5　·　{esc(info["status"])}</b><h1>{esc(info["repository"])}</h1>
    <p>{esc(info.get("commit", ""))}　·　{esc(info.get("elapsed"))} 秒</p>
    <p>{esc(" / ".join(info.get("stack", [])))}　{esc(info.get("adapter", ""))}　生成 {esc(info.get("generated", 0))} 条</p>
    <h2>通过 {tests.get("passed", "—")}　失败 {tests.get("failed", "—")}　错误 {tests.get("errors", "—")}　跳过 {tests.get("skipped", "—")}</h2>
    {details}<p>{links}</p><pre>{esc(info.get("message", ""))}</pre>
    <p>{esc(result.get("verification", ""))}</p><table>{rows}</table></html>"""
    (work / "index.html").write_text(text, encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?")
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--analyze", action="store_true")
    parser.add_argument(
        "--local", action="store_true", help="Use the registered local Git checkout"
    )
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    if args.spec and not args.review:
        parser.error("Use intake.py to analyze a standalone specification")
    if args.review and (not args.spec or args.analyze):
        parser.error("Use --review with --spec and a registered suite")
    settings = Path.home() / ".codex/star-qa.json"
    default = (
        json.loads(settings.read_text(encoding="utf-8-sig"))["projects"]
        if settings.exists()
        else Path.home() / "StarQA"
    )
    projects = Path(os.getenv("STAR_PROJECTS", default)).resolve()
    if args.resume:
        if args.url or args.analyze:
            parser.error("resume takes only the work directory")
        work = args.resume.resolve()
        info = json.loads((work / "analysis.json").read_text(encoding="utf8"))
        if info["status"] != "needs_adapter":
            parser.error("Only resume an unfinished adaptation")
        info.update(adapter="project", status="running")
        info.pop("message", None)
    else:
        try:
            key = repo_id(args.url or "")
        except ValueError as e:
            parser.error(str(e))
        out = (args.output or projects / "Star-Runs").resolve()
        out.mkdir(exist_ok=True, parents=True)
        work = Path(tempfile.mkdtemp(prefix=key.replace("/", "-")[:45] + "-", dir=out))
        info = dict(repository=key, status="running", phase="clone")
    start = time.monotonic()
    code = 3
    try:
        if not args.resume:
            source = "https://github.com/" + key + ".git"
            if args.local:
                entry = adapter_for(key, projects)
                if not entry:
                    raise ValueError("No registered local checkout")
                base = confined(projects, entry["dependencies"][0]["root"])
                if (
                    repo_id(cmd(["git", "remote", "get-url", "origin"], base)).lower()
                    != key.lower()
                ):
                    raise ValueError("Origin mismatch")
                source = base.as_uri()
                info["source_mode"] = "local HEAD"
            cmd(
                [
                    "git",
                    "-c",
                    "core.symlinks=false",
                    "clone",
                    "--depth=1",
                    "--no-recurse-submodules",
                    "--",
                    source,
                    "source",
                ],
                work,
            )
            info["phase"] = "analysis"
            info.update(analyze(work / "source"))
            info["phase"] = "knowledge"
            knowledge.extract(work, info)
            design.discover(work)
            if args.analyze:
                info.update(status="analyzed", message="仅分析，未运行测试。")
                code = 0
            if not args.analyze:
                info["phase"] = "generate"
            if not args.analyze and not prepare(work, info, projects):
                cases = literal_routes(work / "source", info)
                if cases:
                    dump(work / "qa/cases.json", {"contracts": cases})
                    info["draft_contracts"] = len(cases)
                info.update(
                    status="needs_adapter",
                    message="已完成分析，尚未测试。由 Codex 根据 references/github.md 继续适配。",
                )
                code = 4
        if args.resume and (work / "qa/launch.json").is_file():
            http_adapter(work / "qa", info)
        if not args.analyze and code != 4:
            if args.review:
                entry = adapter_for(info["repository"], projects)
                if not entry or info.get("adapter") != entry["suite"]:
                    raise ValueError("A registered test suite is required")
                ops = design.operations(design.load(args.spec))
                design.report(
                    work / "design",
                    ops,
                    json.loads((work / "design/requirements.json").read_text(encoding="utf8")),
                    ["使用显式指定的接口契约"],
                )
                info["reviewed_cases"] = design.attach(
                    work,
                    ops,
                    design.load(args.review),
                    entry["tests"],
                    entry["contracts"][0]["env"],
                )
            knowledge.instrument(work)
            code = run(work, info)
    except Exception as exc:
        info.update(status="error", message=str(exc)[:750])
    finally:
        info["elapsed"] = round(time.monotonic() - start, 2)
        if (work / "knowledge/project.json").exists():
            try:
                registration = adapter_for(info["repository"], projects)
                knowledge.finish(work, info, registration.get("rules", []) if registration else [])
            except Exception as exc:
                info.update(status="error", message="Knowledge report: " + str(exc)[:200])
                code = 3
        report(work, info)
        print(
            json.dumps(
                dict(
                    status=info["status"],
                    phase=info["phase"],
                    report=str(work / "index.html"),
                    result=info.get("result", {}).get("tests"),
                    message=info.get("message"),
                )
            )
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
