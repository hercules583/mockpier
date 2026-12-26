import argparse
import sys
from pathlib import Path

from . import __version__, mcp
from .bundle import kit, pretty
from .client import Client
from .contract import Problem, load_templates, require, unpack, validate
from .host import launch, wait_ready
from .evidence import demo, exercise
from .design import run_design
from .importer import draft, read_document
from .runner import check, junit
from .runtime import sandbox


def arguments():
    parser = argparse.ArgumentParser(prog="mockpier", description="Portable API sandboxes")
    parser.add_argument("--version", action="version", version=__version__)
    subs = parser.add_subparsers(dest="cmd", required=True)
    design = subs.add_parser("design", help="Generate and test a sandbox from a POST sample, HAR, Postman, brief, contract or API document")
    design.add_argument("document", help="Document path or - to read UTF-8 stdin")
    design.add_argument("--brief", help="Additional flow rules, questions and acceptance tests (file or - for stdin)")
    design.add_argument("--out", required=True, help="New workspace directory")
    design.add_argument("--slug")
    design.add_argument("--install", action="store_true", help="Add to a persistent host without overwriting a service")
    trial = subs.add_parser("demo", help="Detect duplicate rewards in two local example shops")
    probe = subs.add_parser("verify", help="Verify exactly one counter change on your local test receiver")
    for command in (trial, probe):
        command.add_argument("--json", metavar="PATH", help="New evidence file, or - for stdout")
    probe.add_argument("--sink", required=True, help="Local test webhook URL")
    probe.add_argument("--observe", required=True, help="Local read-only JSON URL containing {id}")
    probe.add_argument("--field", default="writes", help="Counter path in the observation JSON")
    probe.add_argument("--id", help="Disposable test record ID (random by default)")
    probe.add_argument("--spec", help="A reviewed contract (default: built-in pay)")
    probe.add_argument("--state", default="paid")
    probe.add_argument("--copies", type=int, default=3)
    probe.add_argument("--settle-ms", type=int, default=300, help="Wait after delivery before reading")
    run = subs.add_parser("serve", help="Run a loopback sandbox and dashboard")
    host = subs.add_parser("host", help="Long-running local API with persistent rooms and jobs")
    host.add_argument("--data", default="~/.mockpier", help="State directory (default ~/.mockpier)")
    run.add_argument("--db", default=":memory:", help="SQLite path, in-memory by default")
    for cmd in (run, host):
        cmd.add_argument("--open", action="store_true", help="Open the browser")
        cmd.add_argument("--templates", help="Use this directory of JSON contracts for new rooms")
        cmd.add_argument("--sink", help="Only http://127.0.0.1:PORT/path")
        cmd.add_argument("--sink-room", default="demo")
    status = subs.add_parser("status", help="Wait for the API, database and scheduler")
    status.add_argument("--wait", type=int, default=0, help="Seconds to wait (0-120)")
    fork = subs.add_parser("fork", help="Copy only the source room contracts into a temporary CI room")
    fork.add_argument("--ttl", type=int, default=3600, help="Lifetime in real seconds (1-86400)")
    fork.add_argument("--service", default="pay")
    importer = subs.add_parser("import", help="Draft a contract from a POST sample, HAR, Postman or API description")
    importer.add_argument("document")
    importer.add_argument("--slug", default="partner")
    importer.add_argument("--static", action="store_true")
    importer.add_argument("--out", help="Save the draft as UTF-8 without shell redirection")
    build = subs.add_parser("pack", help="Build a standalone partner kit")
    build.add_argument("spec")
    build.add_argument("--out", required=True)
    test = subs.add_parser("check", help="Run smoke checks or a journey against a running server")
    test.add_argument("--case", help="JSON journey file")
    test.add_argument("--junit", help="JUnit XML output")
    test.add_argument("--json", help="JSON evidence output")
    test.add_argument("--keep", action="store_true", help="Keep the check rooms for inspection")
    test.add_argument("--service")
    source = test.add_mutually_exclusive_group()
    source.add_argument("--local", action="store_true", help="Start a temporary simulator")
    source.add_argument("--spec", help="Start a temporary simulator from one MockPier contract")
    source.add_argument("--from-api", help="Draft and check an API description in one process")
    source.add_argument("--port", type=int, help="Connect to an existing simulator (default 7319)")
    tools = subs.add_parser("mcp", help="MCP over stdio with an isolated automatic sandbox by default")
    connect = tools.add_mutually_exclusive_group()
    connect.add_argument("--port", type=int, help="Attach to an existing server instead")
    connect.add_argument("--templates", help="Directory of JSON contracts for the private sandbox")
    tools.add_argument("--print-config", action="store_true", help="Print JSON with absolute paths")
    tools.add_argument("--service", default="pay")
    ctl = subs.add_parser("do", help="Send a local test command")
    ctl.add_argument("action", choices=["seed", "transition", "advance", "resend", "sync",
                                        "fault", "rule", "reject", "parse", "inspect"])
    ctl.add_argument("payload", nargs="?", default="{}")
    ctl.add_argument("--service", default="pay")
    for p in (run, host, ctl, status, fork, design):
        p.add_argument("--port", type=int, default=7319)
    for p in (tools, ctl, test, fork, design):
        p.add_argument("--room", default="demo")
    return parser


def execute(a):
    if a.cmd == "design":
        run_design(a)
    elif a.cmd in ("demo", "verify"):
        run_evidence(a)
    elif a.cmd in ("host", "serve"):
        launch(a)
    elif a.cmd == "status":
        print(pretty(wait_ready(a.port, a.wait)))
    elif a.cmd == "fork":
        fork = Client(a.room, a.service, a.port).fork(a.ttl)
        print(pretty({"room": fork.room, "base": fork.base_url, "ttl": a.ttl}))
    elif a.cmd == "import":
        data = draft(read_document(a.document), a.slug, not a.static)
        for warning in data["warnings"]:
            print(warning, file=sys.stderr)
        content = pretty(data["spec"]).encode()
        if a.out:
            with open(a.out, "xb") as output:
                output.write(content)
        else:
            sys.stdout.buffer.write(content)
    elif a.cmd == "pack":
        content = kit(validate(unpack(Path(a.spec).read_bytes())))
        with open(a.out, "xb") as output:
            output.write(content)
        print(a.out)
    elif a.cmd == "check":
        if a.local or a.spec or a.from_api:
            require(not a.keep, "--keep requires a persistent server. Run serve first.")
            if a.from_api:
                draft_result = draft(read_document(a.from_api), a.service or "partner")
                for warning in draft_result["warnings"]:
                    print(warning, file=sys.stderr)
                spec = draft_result["spec"]
                templates = {spec["slug"]: spec}
            elif a.spec:
                spec = validate(unpack(Path(a.spec).read_bytes()))
                templates = {spec["slug"]: spec}
            else:
                templates = load_templates()
            with sandbox(templates) as port:
                run_checks(a, port)
        else:
            run_checks(a, a.port if a.port is not None else 7319)
    elif a.cmd == "do":
        client = Client(a.room, a.service, a.port)
        data = client.service_data() if a.action == "inspect" else client.command(a.action, **unpack(a.payload))
        print(pretty(data))
    elif a.cmd == "mcp":
        if a.print_config:
            sys.stdout.buffer.write(pretty(mcp.config(a.room, a.service, a.port, a.templates)).encode())
        elif a.port is not None:
            mcp.serve(a.room, a.service, a.port)
        else:
            with sandbox(load_templates(a.templates)) as port:
                mcp.serve(a.room, a.service, port)


def run_evidence(a):
    if a.json and a.json != "-":
        require(not Path(a.json).exists(), "Use a new evidence path")
    if a.cmd == "demo":
        report = demo()
        code = 0 if report["detected"] else 2
        rows = report["trials"]
    else:
        spec = unpack(Path(a.spec).read_bytes()) if a.spec else load_templates().get("pay")
        require(spec, "Pass --spec with a reviewed service contract")
        report = exercise(spec, sink_url=a.sink, observe_url=a.observe, field=a.field,
                          state=a.state, record_id=a.id, copies=a.copies, settle_ms=a.settle_ms)
        code = {"BLOCKED": 2, "FAIL": 1, "PASS": 0}[report["verdict"]]
        rows = [report]
    if a.json == "-":
        sys.stdout.buffer.write(pretty(report).encode())
    else:
        if a.cmd == "demo":
            print("DEMO | Two local example shops. Your application was NOT tested.")
        else:
            print("LOCAL RECEIVER | One counter at the configured observation time.")
        for row in rows:
            label = ("deduplicated" if row.get("deduplicates") else "unprotected") if a.cmd == "demo" else row["id"]
            print(row["verdict"], label, "| HTTP", row["http"], "|", row["field"],
                  row.get("before", "?"), "->", row.get("after", "?"), "| expected +1")
            if row.get("reason"):
                print(row["reason"])
        if a.cmd == "demo":
            print("Duplicate issue detected and fix verified." if not code else "Demo could not verify both controls.")
        if a.json:
            with open(a.json, "xb") as output:
                output.write(pretty(report).encode())
    if code:
        raise SystemExit(code)


def run_checks(a, port):
    snap = Client(a.room, port=port).snapshot()
    case = unpack(Path(a.case).read_bytes()) if a.case else {}
    if a.case:
        require(isinstance(case, dict) and isinstance(case.get("steps"), list) and case["steps"],
                "A case must contain a non-empty steps array")
        require(not a.service or case.get("service", a.service) == a.service,
                "Case service does not match --service")
    key = a.service or case.get("service")
    require(not key or key in snap["services"], "Unknown service")
    print("Scope: sandbox self-test only. Your application was NOT tested.")
    reports = []
    for slug, svc in snap["services"].items():
        if key and key != slug:
            continue
        report = check(port, svc["spec"], case.get("steps"), a.keep)
        reports.append(report)
        label = "CASE OK" if a.case else "SMOKE OK"
        print((label if report["ok"] else "FAIL"), slug, report["room"],
              f"({len(report['checks'])} checks)")
        if report["static_routes"]:
            print("Static responses:", ", ".join(report["static_routes"]))
        if not report["ok"]:
            print(report["checks"][-1]["message"])
    if a.junit:
        Path(a.junit).write_bytes(junit(reports))
    if a.json:
        Path(a.json).write_text(pretty(reports), encoding="utf-8")
    if not all(r["ok"] for r in reports):
        raise SystemExit(1)


def main(argv=None):
    args = arguments().parse_args(argv)
    try:
        execute(args)
    except (Problem, OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise SystemExit(f"MockPier: {exc}") from exc


if __name__ == "__main__":
    main()
