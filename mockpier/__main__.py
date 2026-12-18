import argparse
import json
import os
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__, mcp
from .bundle import kit, pretty
from .client import Client
from .contract import Problem, load_templates, require, unpack, validate
from .hooks import Sink
from .importer import draft, read_document
from .runner import check, junit
from .server import Server
from .store import Store


def arguments():
    parser = argparse.ArgumentParser(prog="mockpier", description="Portable API sandboxes")
    parser.add_argument("--version", action="version", version=__version__)
    subs = parser.add_subparsers(dest="cmd", required=True)
    run = subs.add_parser("serve", help="Run a loopback sandbox and dashboard")
    run.add_argument("--open", action="store_true", help="Open the browser")
    run.add_argument("--db", default=":memory:", help="SQLite path, in-memory by default")
    run.add_argument("--templates", help="Use this folder instead of the built-in examples")
    run.add_argument("--sink", help="Only http://127.0.0.1:PORT/path")
    run.add_argument("--sink-room", default="demo")
    importer = subs.add_parser("import", help="Draft a contract from an API description")
    importer.add_argument("document")
    importer.add_argument("--slug", default="partner")
    importer.add_argument("--static", action="store_true")
    build = subs.add_parser("pack", help="Build a standalone partner kit")
    build.add_argument("spec")
    build.add_argument("--out", required=True)
    test = subs.add_parser("check", help="Run smoke checks or a journey against a running server")
    test.add_argument("--case", help="JSON journey file")
    test.add_argument("--junit", help="JUnit XML output")
    test.add_argument("--json", help="JSON evidence output")
    test.add_argument("--keep", action="store_true", help="Keep the check rooms for inspection")
    test.add_argument("--service")
    tools = subs.add_parser("mcp", help="MCP over stdio, connected to a running server")
    tools.add_argument("--service", default="pay")
    ctl = subs.add_parser("do", help="Send a local test command")
    ctl.add_argument("action", choices=["seed", "transition", "advance", "resend", "sync",
                                        "fault", "rule", "reject", "parse", "inspect"])
    ctl.add_argument("payload", nargs="?", default="{}")
    ctl.add_argument("--service", default="pay")
    for p in (run, test, tools, ctl):
        p.add_argument("--port", type=int, default=7319)
    for p in (tools, ctl, test):
        p.add_argument("--room", default="demo")
    return parser


def execute(a):
    if a.cmd == "serve":
        sink = Sink(a.sink, os.getenv("MOCKPIER_TEST_SECRET"), a.sink_room) if a.sink else None
        store = Store(load_templates(a.templates), a.db, sink)
        with Server(a.port, store) as http:
            addr = f"http://127.0.0.1:{http.server_port}"
            print(f"MockPier {__version__}  {addr}  |  Local simulation only  |  Ctrl+C to stop", flush=True)
            if a.open:
                threading.Timer(.35, webbrowser.open, args=(addr,)).start()
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass
    elif a.cmd == "import":
        data = draft(read_document(a.document), a.slug, not a.static)
        for warning in data["warnings"]:
            print(warning, file=sys.stderr)
        sys.stdout.buffer.write(pretty(data["spec"]).encode())
    elif a.cmd == "pack":
        content = kit(validate(unpack(Path(a.spec).read_bytes())))
        with open(a.out, "xb") as output:
            output.write(content)
        print(a.out)
    elif a.cmd == "check":
        snap = Client(a.room, port=a.port).snapshot()
        case = unpack(Path(a.case).read_bytes()) if a.case else {}
        key = a.service or case.get("service")
        require(not key or key in snap["services"], "Unknown service")
        reports = []
        for slug, svc in snap["services"].items():
            if key and key != slug:
                continue
            report = check(a.port, svc["spec"], case.get("steps"), a.keep)
            reports.append(report)
            print(("PASS" if report["ok"] else "FAIL"), slug, report["room"],
                  f"({len(report['checks'])} checks)")
            if not report["ok"]:
                print(report["checks"][-1]["message"])
        if a.junit:
            Path(a.junit).write_bytes(junit(reports))
        if a.json:
            Path(a.json).write_text(pretty(reports), encoding="utf-8")
        if not all(r["ok"] for r in reports):
            raise SystemExit(1)
    elif a.cmd == "do":
        client = Client(a.room, a.service, a.port)
        data = client.service_data() if a.action == "inspect" else client.command(a.action, **unpack(a.payload))
        print(pretty(data))
    elif a.cmd == "mcp":
        mcp.serve(a.room, a.service, a.port)


def main(argv=None):
    args = arguments().parse_args(argv)
    try:
        execute(args)
    except (Problem, OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise SystemExit(f"MockPier: {exc}") from exc


if __name__ == "__main__":
    main()
