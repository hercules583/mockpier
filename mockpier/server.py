"""Loopback HTTP boundary. Separate partner routes from sandbox control routes."""
import http.server
import re
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import __version__
from .bundle import collection, kit
from .contract import Problem, ident, pack, require, unpack
from .engine import pick
from .importer import draft

STATIC = Path(__file__).with_name("static")
MIME = {"index.html": "text/html; charset=utf-8", "app.js": "application/javascript; charset=utf-8",
        "style.css": "text/css; charset=utf-8", "mark.svg": "image/svg+xml"}
JSON = "application/json; charset=utf-8"


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True

    def __init__(self, port, store):
        self.store = store
        self.check_lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)
        store.start()

    def server_close(self):
        super().server_close()
        self.store.close()


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "MockPier"
    sys_version = ""
    timeout = 12

    def log_message(self, *args):
        # Deliberately avoid writing request headers, query strings or bodies.
        pass

    def reply(self, status, body, mime=JSON, attachment=None):
        raw = body if isinstance(body, bytes) else pack(body)
        if status in (204, 205, 304):
            raw = b""
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_body(self):
        require(not self.headers.get("Transfer-Encoding"), "Chunked requests unsupported", 400)
        sizes = self.headers.get_all("Content-Length", ["0"])
        require(len(sizes) == 1 and re.fullmatch(r"[0-9]{1,8}", sizes[0]), "Invalid length")
        n = int(sizes[0])
        require(n <= 1_500_000, "Request too large", 413)
        if not n:
            return {}
        require(self.headers.get_content_type() == "application/json", "Expected application/json", 415)
        data = unpack(self.rfile.read(n))
        require(isinstance(data, dict), "JSON object expected")
        return data

    def dispatch(self):
        port = self.server.server_port
        host = self.headers.get("Host", "")
        require(host in {f"127.0.0.1:{port}", f"localhost:{port}"}, "Local hosts only", 403)
        require(self.headers.get("Origin", "http://" + host) == "http://" + host
                and self.headers.get("Sec-Fetch-Site", "none") in {"none", "same-origin"},
                "Cross-origin requests disabled", 403)
        path = unquote(urlsplit(self.path).path)
        require(len(path) < 600 and all(c.isprintable() for c in path), "Invalid path")
        method = self.command
        store = self.server.store
        asset = path[1:] or "index.html"
        if method == "GET" and asset in MIME:
            return self.reply(200, (STATIC / asset).read_bytes(), MIME[asset])
        if path == "/health" and method == "GET":
            return self.reply(200, {"ok": True, "simulation": True})
        if path == "/ready" and method == "GET":
            ready = store.ready()
            return self.reply(200 if ready else 503, {"mockpier": __version__, "ready": ready,
                                                      "persistent": store.persistent})
        route = re.fullmatch(r"/s/([^/]+)/([^/]+)(/.*)", path)
        if route:
            name, slug, target = route.groups()
            code, result, ms = store.call(ident(name), ident(slug), method, target,
                                          self.read_body(), self.headers.get("Idempotency-Key"))
            if ms:
                time.sleep(ms / 1000)
            return self.reply(code, result)
        ctrl = re.fullmatch(r"/api/([^/]+)(?:/([^/]+)(?:/([^/]+))?)?", path)
        require(ctrl, "Unknown path", 404)
        name, op, key = ctrl.groups()
        ident(name, "room")
        if method == "GET":
            snap = store.snapshot(name)
            if not op:
                return self.reply(200, snap)
            s = pick(snap, ident(key, "service"))
            spec = s["spec"]
            if op == "kit":
                return self.reply(200, kit(spec), "application/zip", f"MockPier-{key}.zip")
            if op == "postman":
                base = f"http://127.0.0.1:{port}/s/{name}/{key}"
                return self.reply(200, collection(spec, base), JSON, f"{key}.postman_collection.json")
            if op == "spec":
                return self.reply(200, spec, JSON, f"{key}.mockpier.json")
            if op == "report":
                report = {"room": name, "service": key, "time": snap["time"], "external": snap["external"],
                          "metrics": s["metrics"], "trail": s["trail"],
                          "records": [{"id": i, "provider": ob["state"], "version": ob["version"],
                                       "example_client": s["client"].get(i)} for i, ob in s["items"].items()]}
                report["resources"] = {alias: {"metrics": child["metrics"], "trail": child["trail"]}
                                       for alias, child in s.get("resources", {}).items()}
                return self.reply(200, report, JSON, f"{key}-{name}-trace.json")
            raise Problem("Unknown export", 404)
        require(method == "POST" and op and not key, "Invalid operation", 405)
        require(self.headers.get("X-MockPier") == "local", "Missing X-MockPier: local", 403)
        data = self.read_body()
        if op == "import":
            source = data.get("source")
            if isinstance(source, str) and source.lstrip().startswith("{"):
                source = unpack(source)
            if isinstance(source, dict) and "flows" in source:
                from .design import compile_brief
                spec = compile_brief(source)
                return self.reply(200, {"spec": spec, "warnings": [
                    "Business tests are not run in the editor. Use mockpier design for acceptance checks.",
                    *source.get("questions", [])]})
            return self.reply(200, draft(source, data.get("slug", "partner"), data.get("bind", True)))
        if op in ("check", "case"):
            from .runner import check, regression_case
            service = pick(store.snapshot(name), ident(data.get("service")))
            spec = service["spec"]
            require(op != "case" or not data.get("resource"), "Child records require a multi-resource case")
            case = regression_case(service, ident(data.get("id"))) if op == "case" else None
            require(self.server.check_lock.acquire(blocking=False), "Check already running", 409)
            try:
                result = check(port, spec, case["steps"] if case else None)
                return self.reply(200, {"case": case, "result": result} if case else result)
            finally:
                self.server.check_lock.release()
        return self.reply(200, store.run(name, op, data))

    def handle_api(self):
        try:
            self.dispatch()
        except Problem as error:
            self.reply(error.status, {"error": str(error)})
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            self.reply(400, {"error": "Invalid data structure or field type"})
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_api
