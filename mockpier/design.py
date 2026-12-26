"""Turn an agent's concise business brief or API document into a tested workspace."""
import sys
from pathlib import Path
from time import monotonic

from .bundle import collection, kit, pretty
from .client import Client
from .contract import ident, is_run_room, require, same_json, unpack, validate
from .host import wait_ready
from .importer import draft, read_document, resource_name
from .runner import check
from .samples import from_exchange
from .recordings import from_recording, is_recording, unverified_aliases
from .runtime import sandbox


def compile_brief(brief, base=None):
    """Each key is a POST collection path. First flow owns any parent references."""
    require(isinstance(brief, dict) and set(brief) <= {"name", "slug", "flows", "tests", "questions"},
            "Use name, slug, flows, tests and questions in a design brief")
    flows = brief.get("flows", {})
    require(isinstance(flows, dict) and (flows or base), "Provide a flow or an API document")
    slug = ident(brief.get("slug", "partner"))
    spec = base if base is not None else {"slug": slug, "name": brief.get("name", slug)}
    if "name" in brief:
        spec["name"] = brief["name"]
    by_path = {r["create"]: r for r in [spec, *spec.get("resources", {}).values()] if "create" in r}
    for index, (path, fields) in enumerate(flows.items()):
        allowed = {"key", "server_id", "create_response", "required", "sample", "initial", "states", "read", "response",
                   "webhook", "created_status", "variants", "actions", "link"}
        require(isinstance(fields, dict) and set(fields) <= allowed, f"Unknown flow setting on {path}")
        if base is not None:
            require(path in by_path, f"{path} is not a bound collection in this API document")
            resource = by_path[path]
        elif index == 0:
            resource = spec
        else:
            children = spec.setdefault("resources", {})
            alias = resource_name(path, slug, children)
            resource = children[alias] = {"slug": alias, "name": alias}
        resource.update({k: v for k, v in fields.items() if k != "link"})
        resource["create"] = path
        resource.setdefault("read", path + "/{id}")
        if "link" in fields:
            require(resource is not spec, "Only additional flows can link to the first resource")
            spec.setdefault("links", {})[resource["slug"]] = fields["link"]
    return validate(spec)


def prepare(document, brief_path=None, slug=None):
    return _prepare(document, brief_path, slug)[:4]


def _source(path):
    if str(path) == "-":
        data = sys.stdin.buffer.read(5_000_000)
        require(len(data) < 5_000_000, "Use less than 5 MB of UTF-8 input")
        return data.decode("utf-8-sig")
    return read_document(path)


def _prepare(document, brief_path, slug):
    require(not (str(document) == "-" and str(brief_path) == "-"), "Use stdin for either the document or the brief")
    source = _source(document)
    raw = unpack(source) if source.lstrip().startswith("{") else {}
    require(isinstance(raw, dict), "Expected a JSON object")
    warnings = []
    exchange = None
    if is_recording(raw):
        brief = unpack(_source(brief_path)) if brief_path else {}
        require(isinstance(brief, dict), "Provide a JSON brief for the recording")
        require(not ({"flows", "tests", "questions"} & set(raw)), "Use --brief for recording rules")
        require("entries" not in brief or isinstance(brief["entries"], list), "Use an array of entry numbers")
        exchange = from_recording(raw, slug or brief.get("slug", "partner"),
                                  brief.get("flows", {}), brief.get("entries"))
        spec = compile_brief({k: v for k, v in brief.items() if k not in ("flows", "entries")}, exchange["spec"])
        warnings = exchange["warnings"]
    elif "request" in raw and "response" in raw:
        inline = {k: v for k, v in raw.items() if k not in ("request", "response")}
        require(not (inline and brief_path), "Supply inline rules or --brief, not both")
        brief = unpack(_source(brief_path)) if brief_path else inline
        require(isinstance(brief, dict), "Use a JSON object for the sample brief")
        exchange = from_exchange(raw, slug or brief.get("slug", "partner"), brief.get("flows", {}))
        spec = compile_brief(brief, exchange["spec"])
        warnings = exchange["warnings"]
    elif "flows" in raw:
        require(not brief_path, "A design brief already contains its tests and rules")
        brief = raw
        if slug:
            brief["slug"] = slug
        spec = compile_brief(brief)
    else:
        brief = unpack(_source(brief_path)) if brief_path else {}
        name = slug or brief.get("slug", raw.get("slug", "partner"))
        if "slug" in raw and "paths" not in raw:
            spec = validate(dict(raw, slug=name))
        else:
            generated = draft(source, name)
            warnings, spec = generated["warnings"], generated["spec"]
        spec = compile_brief(brief, spec)
    tests = brief.get("tests", [])
    questions = brief.get("questions", [])
    require(isinstance(questions, list) and all(isinstance(q, str) and q.strip() for q in questions),
            "Questions must be a list of text items")
    require(isinstance(tests, list) and len(tests) <= 20, "Use up to 20 acceptance tests")
    for case in tests:
        require(isinstance(case, dict) and set(case) == {"name", "steps"}
                and isinstance(case["name"], str) and case["name"].strip()
                and isinstance(case["steps"], list) and case["steps"]
                and all(isinstance(step, dict) for step in case["steps"])
                and any(step.get("expect") for step in case["steps"]),
                "Each test needs a name and steps with an explicit expectation")
    return spec, tests, questions, warnings, exchange


def build(document, output, *, brief=None, slug=None, install=False, room="demo", port=7319):
    start = monotonic()
    if install:
        require(not is_run_room(ident(room, "room")), "Use a permanent room for --install. Forked rooms expire")
    spec, tests, questions, warnings, exchange = _prepare(document, brief, slug)
    root = Path(output)
    require(not root.exists(), "Use a new output directory")
    key = spec["slug"]
    with sandbox({key: spec}) as temporary:
        runs = [{"name": "Sandbox smoke", **check(temporary, spec)}]
        if exchange:
            probe = exchange["probe"]
            result = check(temporary, spec, probe["steps"])
            runs.append({"name": probe["name"], **result, "kind": "probe"})
        for case in tests:
            result = check(temporary, spec, case["steps"], started_at=start)
            runs.append({"name": case["name"], **result})
    ok = all(r["ok"] for r in runs)
    first = None
    if not tests:
        warnings.append("No business acceptance cases supplied")
    for run in runs:
        if run["kind"] != "case":
            continue
        observation = next((c for c in run["checks"] if "observation_ms" in c), None)
        if spec.get("server_id") and run["ok"] and not any(c.get("readback") for c in run["checks"]):
            warnings.append(f"{run['name']} needs a GET by captured ID with a business field assertion")
        elif observation is None and run["ok"]:
            warnings.append(f"{run['name']} needs a dynamic response field or stored result assertion")
        if first is None and observation:
            first = {"case": run["name"], "step": observation["name"], "ms": observation["observation_ms"]}
    if exchange and "original" in exchange:
        missing = unverified_aliases(exchange, tests, runs)
        exchange["sample"]["unverified_aliases"] = missing
        if missing:
            warnings.append("Assert renamed fields using distinct new values: " + ", ".join(missing))
    if runs[0]["static_routes"]:
        warnings.append("Static samples require review")
    verdict = "FAIL" if not ok else "REVIEW" if questions or warnings else "PASS"
    report = {"scope": "sandbox", "application_tested": False, "service": key, "verdict": verdict,
              "first_assertion": first, "questions": questions, "warnings": warnings, "tests": len(tests),
              "static_routes": runs[0]["static_routes"], "runs": runs,
              "checks_ms": round((monotonic() - start) * 1000)}
    (root / "templates").mkdir(parents=True)
    (root / "cases").mkdir()
    (root / "templates" / f"{key}.json").write_text(pretty(spec), encoding="utf-8")
    if exchange:
        report["sample"] = exchange["sample"]
        (root / "sample-probe.json").write_text(pretty({"service": key, **exchange["probe"]}), encoding="utf-8")
    for i, case in enumerate(tests, 1):
        (root / "cases" / f"{i:02}.json").write_text(pretty({"service": key, **case}), encoding="utf-8")
    (root / "report.json").write_text(pretty(report), encoding="utf-8")
    (root / "postman.json").write_text(pretty(collection(spec)), encoding="utf-8")
    if verdict == "PASS":
        (root / f"{key}.zip").write_bytes(kit(spec, tests))
    if install and verdict == "PASS":
        ready = wait_ready(port)
        require(ready["persistent"], "For --install start a persistent host first")
        client = Client(room, key, port)
        snap = client.snapshot()
        require(not snap["external"], "Choose a room without external delivery")
        if key in snap["services"]:
            require(same_json(snap["services"][key]["spec"], spec), "Service differs. Use a new slug or room")
            report["installation"] = "reused"
        else:
            client.command("install", spec=spec)
            report["installation"] = "installed"
        report["base"] = client.base_url
        (root / "postman.json").write_text(pretty(collection(spec, client.base_url)), encoding="utf-8")
        (root / "report.json").write_text(pretty(report), encoding="utf-8")
    return report


def run_design(args):
    report = build(args.document, args.out, brief=args.brief, slug=args.slug,
                   install=args.install, room=args.room, port=args.port)
    print(f'{report["verdict"]} | sandbox only | {report["tests"]} acceptance case(s) | {report["checks_ms"]} ms')
    for run in report["runs"]:
        print("  " + ("ok" if run["ok"] else "FAILED"), run["name"], f'({len(run["checks"])} steps)')
        if not run["ok"]:
            last = run["checks"][-1]
            print("  ", last["name"], last["message"])
    for item in report["warnings"] + report["questions"]:
        print("  Review:", item)
    if report["first_assertion"]:
        first = report["first_assertion"]
        print("  First business assertion:", first["case"], "/", first["step"], f'({first["ms"]} ms)')
    if report["static_routes"]:
        print("  Static responses:", ", ".join(report["static_routes"]))
    print("Workspace:", args.out)
    if report.get("base"):
        print(report["installation"].capitalize() + ":", report["base"])
    elif args.install:
        print("Not installed. Resolve failures or open questions and retry with a new output directory.")
    if report["verdict"] == "FAIL":
        raise SystemExit(1)
    if report["verdict"] == "REVIEW":
        raise SystemExit(2)
