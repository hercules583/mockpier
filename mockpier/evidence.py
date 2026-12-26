"""Compare actual application counters across repeated signed callback deliveries."""
import http.client
import http.server
import os
import re
import secrets
import threading
import time
import uuid

from .client import Client
from .contract import Problem, ident, issued_id, number, pack, require, unpack, validate
from .hooks import Sink, verify
from .runtime import running, sandbox


def read_counter(target, field):
    """Read only the contracted integer. Do not include the body in diagnostics."""
    conn = http.client.HTTPConnection("127.0.0.1", target.port, timeout=2)
    try:
        conn.request("GET", target.path, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        reply = conn.getresponse()
        require(reply.status == 200, f"Observation HTTP {reply.status}. Expected 200, including before delivery")
        raw = reply.read(65537)
        require(len(raw) <= 65536, "Observation exceeds 64 KiB")
        value = unpack(raw)
        for part in field.split("."):
            require(isinstance(value, dict) and part in value, "Observation is missing the requested counter")
            value = value[part]
        require(type(value) is int and value >= 0, "Observation must be a non-negative integer")
        return value
    except (OSError, http.client.HTTPException) as exc:
        raise Problem("Cannot read observation endpoint") from exc
    finally:
        conn.close()


def exercise(spec, *, sink_url, observe_url, state="paid", field="writes", copies=3,
             record_id=None, secret=None, settle_ms=300, scope="local_receiver"):
    """A fresh sandbox sends one event N times. The observed delta must be one."""
    spec = validate(spec)
    require("create" in spec and state in spec["states"][spec["initial"]],
            "Use a contract with a valid first transition. Supply --state if needed")
    number(copies, 2, 5)
    number(settle_ms, 0, 10000)
    require(re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", field), "Use a dotted counter field")
    generated = "server_id" in spec
    require(not generated or record_id is None, "Do not specify --id for a server-issued collection")
    key = None if generated else ident(record_id if record_id is not None else "MP-" + uuid.uuid4().hex[:12])
    secret = secret or os.getenv("MOCKPIER_TEST_SECRET")
    sink = Sink(sink_url, secret)
    require(observe_url.count("{id}") == 1, "Include {id} in the local observation path")
    observer = None if generated else Sink(observe_url.replace("{id}", key), secret)
    report = {"scope": scope, "service": spec["slug"], "id": key, "state": state,
              "field": field, "copies": copies, "expected_delta": 1, "settle_ms": settle_ms,
              "http": [], "verdict": "BLOCKED"}
    try:
        if observer:
            report["before"] = read_counter(observer, field)
        with sandbox({spec["slug"]: spec}, sink) as port:
            client = Client(service=spec["slug"], port=port)
            sample = dict(spec["sample"])
            if not generated:
                sample[spec["key"]] = key
            status, body = client.api("POST", spec["create"], sample)
            require(status == spec.get("created_status", 201), "Unable to create the synthetic record")
            if generated:
                key = report["id"] = issued_id(spec, body)
                observer = Sink(observe_url.replace("{id}", key), secret)
                report["before"] = read_counter(observer, field)
            event = client.transition(key, state, copies=copies)["event"]
            report["event"] = event
            deadline = time.monotonic() + 12
            while True:
                data = client.service_data()
                history = [e for e in reversed(data["trail"]) if e.get("event") == event
                           and e["type"] in ("delivered", "error")]
                report["http"] = [e["status"] for e in history]
                if not data["jobs"]:
                    break
                require(time.monotonic() < deadline, "Timed out waiting for callback delivery")
                if history and history[-1]["type"] == "error":
                    client.advance(15)
                time.sleep(.05)
            require(sum(200 <= x < 300 for x in report["http"]) == copies,
                    "Incomplete delivery. Check the test URL, signature and receiver logs")
            time.sleep(settle_ms / 1000)
            report["after"] = read_counter(observer, field)
        report["delta"] = report["after"] - report["before"]
        report["verdict"] = "PASS" if report["delta"] == 1 else "FAIL"
    except (OSError, Problem, http.client.HTTPException) as exc:
        report["reason"] = str(exc)
    return report


# A deliberately faulty shop and a shop that deduplicates. Both expose identical
# HTTP endpoints. The probe reads the business result through GET only.
class RewardShop(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data=None):
        body = b"" if data is None else pack(data)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        match = re.fullmatch(r"/rewards/([A-Za-z0-9_-]+)", self.path)
        if not match:
            return self.reply(404)
        with self.server.lock:
            count = self.server.rewards.get(match[1], 0)
        self.reply(200, {"rewards": {"issued": count}})

    def do_POST(self):
        self.connection.settimeout(2)
        if self.path != "/hook":
            return self.reply(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                return self.reply(413)
            body = self.rfile.read(size)
            if not verify(self.server.secret, self.headers.get("X-MockPier-Time"), body,
                          self.headers.get("X-MockPier-Signature")):
                return self.reply(401)
            event = unpack(body)
            if event["state"] != "paid":
                return self.reply(422)
            key, token = ident(event["id"]), ident(event["event_id"])
        except (Problem, ValueError, TypeError, KeyError):
            return self.reply(400)
        with self.server.lock:
            if not self.server.deduplicate or token not in self.server.seen:
                self.server.rewards[key] = self.server.rewards.get(key, 0) + 1
                self.server.seen.add(token)
        self.reply(204)


def demo():
    """Offline, with independent HTTP listeners and a negative control."""
    spec = {"slug": "checkout", "name": "Checkout", "key": "order_id",
            "create": "/orders", "read": "/orders/{id}", "sample": {"order_id": "TRY-1"},
            "initial": "pending", "states": {"pending": ["paid"], "paid": []}}
    trials = []
    for deduplicate in (False, True):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RewardShop)
        server.lock = threading.Lock()
        server.secret = secrets.token_hex(24)
        server.deduplicate = deduplicate
        server.rewards, server.seen = {}, set()
        with running(server) as port:
            base = f"http://127.0.0.1:{port}"
            result = exercise(spec, sink_url=base + "/hook", observe_url=base + "/rewards/{id}",
                              field="rewards.issued", secret=server.secret, settle_ms=0, scope="demo")
            result["deduplicates"] = deduplicate
            trials.append(result)
    detected = [r.get("delta") for r in trials] == [3, 1]
    return {"scope": "demo", "application_tested": False, "detected": detected, "trials": trials}
