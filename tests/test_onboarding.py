"""Exercise the checkout as an end user from a fresh working directory."""
import http.server
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit

from examples.merchant import Receiver
from mockpier.runtime import running

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-E", "-S", "-m", "mockpier"]


def invoke(*args, **kwargs):
    return subprocess.run([*CLI, *args], cwd=ROOT, capture_output=True, timeout=30, **kwargs)


def mcp_calls(*calls):
    payloads = [("initialize", {"protocolVersion": "2025-11-25"}), ("notifications/initialized", {})]
    payloads.extend(("tools/call", {"name": name, "arguments": fields}) for name, fields in calls)
    return b"".join((json.dumps({"jsonrpc": "2.0", "method": method, "params": params,
                                 **({} if i == 1 else {"id": i})}) + "\n").encode()
                    for i, (method, params) in enumerate(payloads))


class AgentTest(unittest.TestCase):
    def test_generated_command_works_from_any_folder_and_owns_a_private_server(self):
        config = json.loads(invoke("mcp", "--print-config", check=True).stdout)["mcpServers"]["mockpier"]
        body = {"order_id": "Q1", "amount": 19, "currency": "CNY"}
        raw = mcp_calls(("inspect", {}), ("request", {"method": "POST", "path": "/orders", "body": body}),
                        ("transition", {"id": "Q1", "state": "paid", "copies": 3}),
                        ("request", {"method": "GET", "path": "/orders/Q1"}),
                        ("replay", {"id": "Q1"}), ("request", {"method": "GET", "path": "/../other"}),
                        ("check", {}))
        with tempfile.TemporaryDirectory() as folder:
            proc = subprocess.run([config["command"], *config["args"]], cwd=folder, input=raw,
                                  capture_output=True, check=True, timeout=30)
        results = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(results[0]["protocolVersion"], "2025-11-25")
        self.assertEqual(len(results), 8)
        self.assertTrue(results[6]["isError"])
        def data(n):
            return json.loads(results[n]["content"][0]["text"])
        self.assertEqual(data(1)["receiver"], "example")
        self.assertEqual(data(2)["status"], 201)
        self.assertEqual(data(4)["body"]["status"], "paid")
        self.assertTrue(data(5)["result"]["ok"])
        self.assertFalse(data(7)["application_tested"])
        with socket.socket() as sock:
            sock.settimeout(.4)
            self.assertNotEqual(sock.connect_ex(("127.0.0.1", urlsplit(data(1)["base"]).port)), 0)

    def test_sandbox_self_check_from_api_without_a_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp, "evidence.json"))
            raw = invoke("check", "--from-api", "examples/partner.json", "--json", path, check=True)
            self.assertIn(b"NOT tested", raw.stdout)
            report = json.loads(Path(path).read_bytes())[0]
            self.assertEqual(report["scope"], "sandbox")
            self.assertFalse(report["application_tested"])
            self.assertTrue(report["ok"])

    def test_demo_detects_known_bug_despite_identical_204s(self):
        demo = json.loads(invoke("demo", "--json", "-", check=True).stdout)
        self.assertEqual([r["verdict"] for r in demo["trials"]], ["FAIL", "PASS"])
        self.assertTrue(demo["detected"])
        self.assertFalse(demo["application_tested"])
        for row in demo["trials"]:
            self.assertEqual(row["http"], [204] * 3)

    def test_verify_an_independent_application_with_retry_and_a_missing_counter(self):
        secret = secrets.token_hex(20)
        with running(Receiver(secret, fail_first=True)) as port:
            base = f"http://127.0.0.1:{port}"
            args = ["verify", "--sink", base + "/hook", "--observe", base + "/orders/{id}",
                    "--settle-ms", "0", "--json", "-"]
            env = dict(os.environ, MOCKPIER_TEST_SECRET=secret)
            ok = invoke(*args, env=env, check=True)
            report = json.loads(ok.stdout)
            self.assertEqual(report["scope"], "local_receiver")
            self.assertEqual(report["delta"], 1)
            self.assertEqual(report["http"], [503, 204, 204, 204])
            self.assertNotIn(secret.encode(), ok.stdout)
            invalid = invoke(*args, "--field", "missing", env=env)
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(json.loads(invalid.stdout)["verdict"], "BLOCKED")
            self.assertEqual(json.loads(invalid.stdout)["http"], [])

    def test_verify_detects_unprocessed_notifications_and_refuses_redirects(self):
        class ReceiverWithoutWrites(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.send_response(302 if self.path.startswith("/redirect") else 200)
                self.send_header("Location", "/ignored")
                self.end_headers()
                self.wfile.write(b'{"writes":12}')
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.end_headers()
        with running(http.server.HTTPServer(("127.0.0.1", 0), ReceiverWithoutWrites)) as port:
            base = f"http://127.0.0.1:{port}"
            for path, code in (("/orders/{id}", 1), ("/redirect/{id}", 2)):
                proc = invoke("verify", "--sink", base + "/hook", "--observe", base + path,
                              "--json", "-", "--settle-ms", "0",
                              env=dict(os.environ, MOCKPIER_TEST_SECRET=secrets.token_hex(24)))
                self.assertEqual(proc.returncode, code)
                self.assertEqual(json.loads(proc.stdout)["verdict"], "FAIL" if code == 1 else "BLOCKED")
