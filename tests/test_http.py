import concurrent.futures
import contextlib
import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from examples.merchant import Receiver
from mockpier.client import Client
from mockpier.contract import Problem, load_templates
from mockpier.hooks import Sink, sign, verify
from mockpier.server import Server
from mockpier.store import Store


ROOT = Path(__file__).resolve().parents[1]
ORDER = {"order_id": "QA-1", "amount": 1900, "currency": "CNY"}


@contextlib.contextmanager
def running(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(3)


def eventually(predicate, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.04)
    raise AssertionError("condition did not hold before deadline")


class HTTPTest(unittest.TestCase):
    def setUp(self):
        self.context = running(Server(0, Store(load_templates())))
        self.port = self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.c = Client(port=self.port)

    def test_create_validate_read_and_refund(self):
        for bad in [0, -1, True, 1.01, "10"]:
            self.assertEqual(self.c.api("POST", "/orders", dict(ORDER, amount=bad))[0], 422)
        self.assertEqual(self.c.api("POST", "/orders", ORDER)[0], 201)
        self.assertEqual(self.c.api("POST", "/orders/QA-1/refund")[0], 409)
        self.c.transition("QA-1", "paid")
        self.assertEqual(self.c.api("POST", "/orders/QA-1/refund")[1]["status"], "refunding")
        self.c.transition("QA-1", "refunded")
        self.assertEqual(self.c.api("GET", "/orders/QA-1")[1]["status"], "refunded")
        with self.assertRaises(Problem):
            self.c.transition("QA-1", "paid")
        self.assertEqual(self.c.service_data()["client"]["QA-1"]["writes"], 3)

    def test_concurrent_idempotency(self):
        def create(_):
            return self.c.api("POST", "/orders", ORDER, "retry-1")
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            results = list(pool.map(create, range(16)))
        self.assertTrue(all(r == results[0] and r[0] == 201 for r in results))
        self.assertEqual(len(self.c.service_data()["items"]), 1)
        self.assertEqual(self.c.api("POST", "/orders", dict(ORDER, amount=9), "retry-1")[0], 409)
        self.assertEqual(self.c.api("POST", "/orders", ORDER)[0], 409)

    def test_room_and_clock_isolation(self):
        other = Client("b", port=self.port)
        for c in (self.c, other):
            c.api("POST", "/orders", ORDER)
            c.transition("QA-1", "paid", copies=3, delay=1800)
        self.c.advance(1801)
        self.assertEqual(self.c.service_data()["metrics"]["ignored"], 2)
        self.assertFalse(other.service_data()["client"])
        self.assertEqual(other.snapshot()["offset"], 0)
        self.assertEqual(len(other.service_data()["jobs"]), 3)

    def test_drop_sync_replay(self):
        self.c.api("POST", "/orders", ORDER)
        ev = self.c.transition("QA-1", "paid", copies=0)
        self.assertEqual(self.c.service_data()["metrics"]["missed"], 1)
        self.c.command("sync", id="QA-1")
        self.c.command("resend", event=ev["event"])
        s = self.c.service_data()
        self.assertEqual(s["client"]["QA-1"]["writes"], 1)
        self.assertEqual(s["metrics"]["ignored"], 1)

    def test_automatic_transition_with_two_retries(self):
        self.c.command("rule", state="paid", wait=100, delay=200)
        self.c.command("reject", count=2)
        self.c.api("POST", "/orders", ORDER)
        self.c.advance(400)
        s = self.c.service_data()
        self.assertEqual(s["metrics"]["retry"], 2)
        self.assertEqual(s["metrics"]["sent"], 3)
        self.assertEqual(s["client"]["QA-1"]["writes"], 1)

    def test_manual_change_cancels_scheduled_rule(self):
        self.c.command("rule", state="paid", wait=100)
        self.c.api("POST", "/orders", ORDER)
        self.c.transition("QA-1", "failed")
        self.c.advance(200)
        self.assertEqual(self.c.service_data()["items"]["QA-1"]["state"], "failed")

    def test_fault_consumption_scope_and_recovery(self):
        self.c.command("fault", status=429, method="GET", count=2)
        self.assertEqual(self.c.api("POST", "/orders", ORDER)[0], 201)
        codes = [self.c.api("GET", "/orders/QA-1")[0] for _ in range(3)]
        self.assertEqual(codes, [429, 429, 200])
        self.c.command("fault", status=0, ms=50)
        start = time.monotonic()
        self.assertEqual(self.c.api("GET", "/orders/QA-1")[0], 200)
        self.assertGreaterEqual(time.monotonic()-start, .044)

    def test_group_seed_is_atomic(self):
        groups = self.c.command("parse", text="准备10笔已支付订单，3笔用优惠券，2笔用积分")["groups"]
        self.assertEqual([g["count"] for g in groups], [3, 2, 5])
        with self.assertRaises(Problem):
            self.c.command("seed", groups=groups+[{"state": "illegal"}])
        self.assertFalse(self.c.service_data()["items"])
        self.c.command("seed", groups=groups)
        values = [i["input"]["discount"] for i in self.c.service_data()["items"].values()]
        self.assertEqual(values.count("coupon"), 3)
        self.assertEqual(len(values), 10)

    def test_control_boundaries(self):
        for headers in ({}, {"X-MockPier": "local", "Origin": "https://unrelated.invalid"},
                        {"X-MockPier": "local", "Host": "unrelated.invalid"}):
            with contextlib.closing(http.client.HTTPConnection("127.0.0.1", self.port)) as conn:
                conn.request("POST", "/api/demo/advance", '{"seconds":10}',
                             headers={"Content-Type": "application/json", **headers})
                self.assertEqual(conn.getresponse().status, 403)
        self.assertEqual(self.c.snapshot()["offset"], 0)

    def test_bundled_regression_matches_current_export(self):
        self.c.api("POST", "/orders", ORDER)
        self.c.transition("QA-1", "paid", copies=3)
        result = self.c.command("case", id="QA-1")
        self.assertEqual(result["case"],json.loads((ROOT/"examples/pay-case.json").read_text(encoding="utf-8")))
        self.assertTrue(result["result"]["ok"])

    def test_regression_replaces_source_inputs_and_exercises_delayed_duplicates(self):
        self.c.api("POST", "/orders", dict(ORDER, note="customer detail"))
        self.c.transition("QA-1","paid",delay=1800,copies=3)
        self.c.transition("QA-1","refunding")
        self.c.transition("QA-1","refunded")
        replay = self.c.command("case",id="QA-1")
        self.assertNotIn("customer detail",json.dumps(replay))
        self.assertNotIn("QA-1",json.dumps(replay))
        self.assertTrue(replay["result"]["ok"])
        self.assertEqual(replay["case"]["steps"][-1]["expect"]["metrics.sent"], 5)
        self.assertEqual(len(self.c.service_data()["jobs"]),3)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pay-case.json"
            path.write_text(json.dumps(replay["case"]), encoding="utf-8")
            completed = subprocess.run([sys.executable, "-m", "mockpier","check",
                                        "--port",str(self.port),"--case",str(path)],
                                       capture_output=True, cwd=ROOT)
            self.assertEqual(completed.returncode,0,completed.stderr)
            case = replay["case"]
            case["steps"][-1]["expect"]["metrics.sent"] = 1
            path.write_text(json.dumps(case), encoding="utf-8")
            broken = subprocess.run([sys.executable, "-m", "mockpier","check",
                                     "--port",str(self.port),"--case",str(path)],capture_output=True,cwd=ROOT)
            self.assertEqual(broken.returncode,1)
            self.assertIn(b"FAIL",broken.stdout)

    def test_regression_without_delivery_and_unordered_keys(self):
        self.c.api("POST", "/orders", ORDER, "first")
        same = dict(reversed(list(ORDER.items())))
        self.assertEqual(self.c.api("POST", "/orders", same, "first")[0],201)
        self.c.transition("QA-1","paid",copies=0)
        result = self.c.command("case",id="QA-1")
        self.assertTrue(result["result"]["ok"])
        self.assertEqual(result["case"]["steps"][-1]["expect"]["client"], {})

    def test_real_cli_and_mcp_round_trip(self):
        args = [sys.executable, "-m", "mockpier"]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, "report.xml")
            proc = subprocess.run(args+["check", "--port", str(self.port), "--junit", str(out),
                                  "--case", "examples/late-payment.json"], cwd=ROOT, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('failures="0"', out.read_text())
            self.assertEqual(self.c.snapshot()["rooms"], ["demo"])
        payloads = [("initialize", {}), ("tools/list", {}),
                    ("tools/call", {"name": "seed", "arguments": {"groups": [{"state":"paid"}]}}),
                    ("tools/call", {"name": "inspect", "arguments": {"service": "ship"}})]
        raw = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p))+"\n"
                      for i, (m, p) in enumerate(payloads))
        proc = subprocess.run(args+["mcp", "--port", str(self.port)], cwd=ROOT, text=True,
                              input=raw, capture_output=True, check=True)
        rows = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual({t["name"] for t in rows[1]["tools"]},
                         {"inspect", "transition", "advance", "seed", "fault", "rule", "check", "request", "replay"})
        self.assertIn('"count": 1', rows[2]["content"][0]["text"])
        self.assertTrue(rows[3]["isError"])
        self.assertEqual(len(self.c.service_data()["items"]), 1)


class SinkTest(unittest.TestCase):
    def test_real_signed_callbacks_to_independent_receiver(self):
        key = secrets.token_hex(20)
        receiver = Receiver(key, fail_first=True)
        with running(receiver) as port:
            sink = Sink(f"http://127.0.0.1:{port}/hook", key)
            with running(Server(0, Store(load_templates(), sink=sink))) as sandbox:
                client = Client(port=sandbox)
                client.api("POST", "/orders", ORDER)
                client.transition("QA-1", "paid", copies=3)
                eventually(lambda: client.service_data()["metrics"]["retry"] == 1)
                client.advance(15)
                eventually(lambda: client.service_data()["metrics"]["sent"] == 4)
                self.assertEqual(receiver.attempts, 4)
                self.assertEqual(receiver.ignored, 2)
                self.assertEqual(receiver.ledger["QA-1"], {"version": 2, "status": "paid", "writes": 1})
                self.assertFalse(client.service_data()["client"])
                self.assertFalse(Client("isolated", port=sandbox).snapshot()["external"])

    def test_signature_and_timestamp(self):
        secret = secrets.token_hex(20)
        stamp = str(int(time.time()))
        sig = sign(secret, stamp, b"ok")
        self.assertTrue(verify(secret, stamp, b"ok", sig))
        self.assertFalse(verify(secret, stamp, b"changed", sig))
        self.assertFalse(verify(secret, "1", b"ok", sign(secret, "1", b"ok")))

    def test_destinations_are_explicit_loopback_only(self):
        for dest in ("http://example.invalid/a", "https://127.0.0.1:80/test", "http://localhost:90/test",
                     "http://127.0.0.1:8080/test?url=x", "http://user@127.0.0.1:90/test"):
            with self.assertRaises(Problem):
                Sink(dest, secrets.token_hex(16))
