"""Read-only contract import and reviewable test design. No server or example is executed."""

import html
import json
import re
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path
from zipfile import ZipFile


def document(path):
    path = Path(path)
    if path.stat().st_size > 8_000_000:
        raise ValueError("Document exceeds 8 MB")
    if path.suffix.lower() == ".docx":
        with ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > 10_000_000:
                raise ValueError("DOCX too large")
            root = ET.fromstring(z.read("word/document.xml"))
            return "\n".join(
                "".join(t.text or "" for t in p.findall(".//{*}t")) for p in root.findall(".//{*}p")
            )
    return path.read_text(encoding="utf-8-sig")


def load(path):
    raw = document(path)
    if Path(path).suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("Install PyYAML in the Skill interpreter for YAML input") from exc
        data = yaml.safe_load(raw)
    else:
        data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    return data


def resolve(spec, obj):
    seen = set()
    while isinstance(obj, dict) and "$ref" in obj:
        ref = obj["$ref"]
        if not ref.startswith("#/") or ref in seen or len(seen) > 20:
            raise ValueError("Only acyclic local references supported")
        seen.add(ref)
        obj = spec
        for key in ref[2:].split("/"):
            obj = obj[key.replace("~1", "/").replace("~0", "~")]
    return obj


def design_values(s):
    values = []
    if s.get("type") in ("integer", "string", "array"):
        lo, hi = {
            "integer": ("minimum", "maximum"),
            "string": ("minLength", "maxLength"),
            "array": ("minItems", "maxItems"),
        }[s["type"]]
        bounds = [s.get(lo), s.get(hi)]
        for i, k in enumerate(("exclusiveMinimum", "exclusiveMaximum")):
            x = s.get(k)
            if type(x) == int:
                bounds[i] = x
            if (x is True or type(x) == int) and type(bounds[i]) == int:
                bounds[i] += 1 if i == 0 else -1
        l, h = bounds
        if s["type"] != "integer" and l is None:
            l = 0
        for b in bounds:
            if type(b) == int:
                for n in [b - 1, b, b + 1]:
                    if s["type"] != "integer" and n < 0:
                        continue
                    row = {
                        "value": n,
                        "class": "outside"
                        if (l is not None and n < l) or (h is not None and n > h)
                        else "inside",
                        "unit": "value" if s["type"] == "integer" else "length",
                    }
                    if row not in values:
                        values.append(row)
    if "enum" in s:
        values.extend([{"class": "enum_member", "index": 0}, {"class": "not_in_enum"}])
    if s.get("type") == "boolean":
        values.extend([{"value": True}, {"value": False}])
    return values


def field(spec, p, location, name, required):
    s = resolve(spec, p)
    return dict(
        location=location,
        name=name,
        type=s.get("type", "unknown"),
        required=required,
        partitions=design_values(s) + ([{"class": "missing"}] if required else []),
    )


def operations(spec):
    if str(spec.get("swagger")) != "2.0" and not re.match(
        r"^3\.[01](?:\.|$)", str(spec.get("openapi", ""))
    ):
        raise ValueError("Expected Swagger 2.0 or OpenAPI 3.0/3.1")
    out = []
    for path, item in spec["paths"].items():
        item = resolve(spec, item)
        for method, op in item.items():
            if method not in ("get", "post", "put", "delete", "patch", "head", "options", "trace"):
                continue
            fields = {}
            body = resolve(spec, op.get("requestBody", {}))
            schema = body.get("content", {}).get("application/json", {}).get("schema")
            required = body.get("required", False)
            for param in item.get("parameters", []) + op.get("parameters", []):
                p = resolve(spec, param)
                if p["in"] == "body":
                    schema = p.get("schema")
                    required = p.get("required", False)
                else:
                    key = p["in"], p["name"]
                    fields[key] = field(
                        spec,
                        p.get("schema", p),
                        *key,
                        p.get("required", False) or p["in"] == "path",
                    )
            if schema:
                obj = resolve(spec, schema)
                fields["body", "$"] = field(spec, obj, "body", "$", required)
                for name, s in obj.get("properties", {}).items():
                    fields["body", name] = field(
                        spec, s, "body", name, name in obj.get("required", [])
                    )
            params = list(fields.values())
            responses = {}
            for code, response in op.get("responses", {}).items():
                response = resolve(spec, response)
                rs = resolve(
                    spec,
                    response.get("schema")
                    or response.get("content", {}).get("application/json", {}).get("schema", {}),
                )
                responses[str(code)] = dict(type=rs.get("type"), required=rs.get("required", []))
            factors = [p["location"] + "." + p["name"] for p in params if p["required"]][:4]
            decisions = (
                [
                    dict(zip(factors, states))
                    for states in product([True, False], repeat=len(factors))
                ]
                if len(factors) > 1
                else []
            )
            decisions = [
                r
                for r in decisions
                if r.get("body.$", True)
                or not any(v for k, v in r.items() if k.startswith("body.") and k != "body.$")
            ]
            out.append(
                dict(
                    operation=method.upper() + " " + path,
                    fields=params,
                    responses=responses,
                    decision_table=decisions,
                    priority="P1" if method == "get" else "P0",
                    security=[list(x) for x in op.get("security", spec.get("security", []))],
                )
            )
    return out


def requirements(path):
    rows = []
    for n, line in enumerate(document(path).splitlines(), 1):
        if re.search(
            r"password|authorization|cookie|token|密码|密钥|[\w.+-]+@|1[3-9]\d{9}", line, re.I
        ):
            continue
        endpoints = re.findall(
            r"\b(GET|POST|PUT|DELETE|PATCH)\b[ \x60|:：]+(/[\w/{}.:-]*)", line, re.I
        )
        bounds = re.findall(r"(最多|至少|不超过|不得超过|最少|上限为|最大为)\s*(\d+)", line)
        tags = [
            label
            for label, pattern in [
                ("校验", "必填|必须|不得|不能|不允许|禁止|唯一|重复|must|required"),
                ("状态", "未登录|登录后|状态|取消|完成|恢复|下架"),
                ("边界", "限购|最大|最小|最多|至少|不得超过|不超过|最少|上限为"),
            ]
            if re.search(pattern, line, re.I)
        ]
        if not tags and not endpoints:
            continue
        rows.append(
            dict(
                source=Path(path).name,
                line=n,
                text=line.strip()[:250],
                tags=tags,
                scenarios=[
                    {"method": tag, "check": check}
                    for tag, check in [
                        ("校验", "有效输入与拒绝路径分别断言，失败后核对数据未改变"),
                        ("状态", "核对前置状态、允许与禁止的转换以及重复操作结果"),
                        ("边界", "核对边界前一位、边界值、后一位及持久化结果"),
                    ]
                    if tag in tags
                ],
                operations=[v.upper() + " " + p for v, p in endpoints],
                priority="P0"
                if re.search("订单|支付|库存|金额|权限", line)
                else "P1"
                if tags
                else "P2",
                boundaries=[
                    {"constraint": op + v, "values": [int(v) - 1, int(v), int(v) + 1]}
                    for op, v in bounds
                ],
            )
        )
    return rows


def report(folder, ops, req, notes):
    folder.mkdir(exist_ok=True)

    def save(name, obj):
        (folder / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")

    templates = []
    for index, op in enumerate(ops):
        op["sources"] = [
            dict(source=r["source"], line=r["line"])
            for r in req
            if op["operation"] in r["operations"]
        ]
        if not op["operation"].startswith("GET "):
            continue
        templates.append(
            dict(
                id=f"get-{index + 1}",
                operation=op["operation"],
                status=next(
                    (int(c) for c in op["responses"] if re.fullmatch("2[0-9]{2}", c)), None
                ),
                path={name: None for name in re.findall(r"\{([^{}]+)\}", op["operation"])},
                query={
                    f["name"]: None
                    for f in op["fields"]
                    if f["location"] == "query" and f["required"]
                },
                fields={},
                contains="",
            )
        )
    save("review-draft.json", {"cases": templates})
    save("operations.json", ops)
    save("requirements.json", req)
    save("notes.json", notes)
    esc = html.escape
    cards = []
    for op in ops:
        title = esc(op["operation"])
        cards.append(
            f"<details><summary>{op['priority']}　{title}</summary><pre>{esc(json.dumps(op, ensure_ascii=False, indent=2))}</pre></details>"
        )
    rows = "".join(
        f"<tr><td>{r['priority']}</td><td>{esc(r['source'])} # {r['line']}</td><td>{esc(r['text'])}</td><td>{esc(str([b['values'] for b in r['boundaries']]))}</td></tr>"
        for r in req
    )
    text = f"""<!doctype html><meta charset="utf-8"><title>Star 5.5 · 测试设计</title><style>body{{max-width:1100px;margin:4% auto;font:16px/1.65 system-ui;color:#153450;padding:14px}}td,summary{{padding:10px;border-bottom:1px solid #dde6ee}}summary{{cursor:pointer}}table{{width:100%}}pre,td{{overflow-wrap:anywhere;white-space:pre-wrap}}</style><h1>测试设计草稿</h1><p>契约操作 {len(ops)} 项 · 需求候选 {len(req)} 条。优先级和边界值需复核。判定表 true 表示提供该字段。设计草稿不计入测试通过数。</p>
    <p>{esc(" · ".join(notes))}</p><a href="operations.json">接口与设计数据</a>　<a href="requirements.json">需求追溯</a>　<a href="review-draft.json">GET 用例草稿</a>
    <h2>接口、等价类及判定表</h2>{"".join(cards)}<h2>需求与边界</h2><table><tr><th>优先级</th><th>文档位置</th><th>原文节选</th><th>边界候选</th></tr>{rows}</table>"""
    (folder / "index.html").write_text(text, encoding="utf8")


def discover(work):
    src = work / "source"
    ops, req, notes = [], [], []
    for p in sorted(src.rglob("*")):
        if (
            p.is_symlink()
            or not p.is_file()
            or not p.resolve().is_relative_to(src)
            or ".git" in p.parts
        ):
            continue
        try:
            if p.stem.lower() in ("openapi", "swagger") and p.suffix.lower() in (
                ".json",
                ".yaml",
                ".yml",
            ):
                ops.extend(operations(load(p)))
            elif p.suffix.lower() in (".md", ".txt") and (
                p.stem.lower() in ("api", "readme", "requirements", "prd")
                or any(w in p.name for w in ("说明", "需求", "规则"))
            ):
                req.extend(requirements(p))
        except Exception as error:
            notes.append(p.name + " · " + type(error).__name__)
    report(work / "design", ops, req, notes)


def compile_cases(ops, review):
    index = {o["operation"]: o for o in ops}
    if len(index) != len(ops):
        raise ValueError("Ambiguous operations")
    cases = []
    seen = set()
    for item in review["cases"]:
        key = item["operation"]
        if not key.startswith("GET ") or key not in index:
            raise ValueError("Select an imported GET operation")
        name = item["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in seen:
            raise ValueError("Invalid or duplicate case ID")
        seen.add(name)
        path = key[4:]
        if set(item.get("path", {})) != set(re.findall(r"\{([^{}]+)\}", path)):
            raise ValueError("Path parameters must match the template")
        query = item.get("query", {})
        if not isinstance(query, dict) or any(
            re.search("password|secret|token|authorization|cookie|api.?key", k, re.I) or v is None
            for k, v in query.items()
        ):
            raise ValueError(
                "Use environment-based authentication and explicit non-sensitive parameters"
            )
        for field, value in item.get("path", {}).items():
            if value is None:
                raise ValueError("Unresolved path parameter")
            if not re.fullmatch(r"[\w-]+", str(value)):
                raise ValueError("Invalid path parameter")
            path = path.replace("{" + field + "}", str(value))
        if not re.fullmatch(r"/[\w/.-]*", path) or "//" in path or ".." in path:
            raise ValueError("Invalid request path")
        expected = item.get("fields", {})
        contains = item.get("contains", "")
        if (
            not isinstance(expected, dict)
            or not isinstance(contains, str)
            or not (expected or contains.strip())
        ):
            raise ValueError("Business assertion required")
        status = str(item["status"])
        responses = index[key]["responses"]
        if (
            not re.fullmatch("[1-5][0-9]{2}", status)
            or status not in responses
            and "default" not in responses
        ):
            raise ValueError("Status not in contract")
        response = responses.get(status, responses.get("default"))
        cases.append(
            dict(
                id=name,
                path=path,
                query=item.get("query", {}),
                status=int(status),
                fields=expected,
                contains=contains,
                required=response["required"],
                response_type=response["type"],
                origin=key,
            )
        )
    if not cases:
        raise ValueError("Empty case selection")
    return cases


def attach(work, ops, review, tests="tests", base_env="STAR_TARGET", auth="none", header=""):
    import shutil

    qa = work / "qa"
    cases = compile_cases(ops, review)
    config = dict(cases=cases, base_env=base_env, auth=auth, header=header)
    target = (qa / tests).resolve()
    if not target.is_relative_to(qa.resolve()) or not target.is_dir():
        raise ValueError("Invalid suite directory")
    path = target / "test_star_reviewed.py"
    if path.exists():
        raise ValueError("Refusing to replace existing tests")
    (qa / "reviewed.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf8"
    )
    shutil.copyfile(Path(__file__).resolve().parents[1] / "assets/test_reviewed.py", path)
    return len(cases)
