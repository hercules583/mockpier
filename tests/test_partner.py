import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from mockpier.bundle import kit
from mockpier.contract import Problem, load_templates, validate
from mockpier.importer import draft, read_document
from mockpier.store import Store

ROOT = Path(__file__).resolve().parents[1]


class PartnerTest(unittest.TestCase):
    def setUp(self):
        self.templates = load_templates()
        self.store = Store(self.templates)
        self.addCleanup(self.store.close)
        self.source = read_document(ROOT / "examples/partner.json")

    def test_partner_example_and_all_builtin_smoke_journeys(self):
        from mockpier.server import Server
        from mockpier.runner import check
        import threading
        templates = {**self.templates, **load_templates(ROOT / "examples/invoice")}
        with Server(0, Store(templates)) as server:
            thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                for spec in templates.values():
                    report = check(server.server_port, spec)
                    self.assertTrue(report["ok"], report)
                case = json.loads((ROOT / "examples/invoice-case.json").read_text(encoding="utf-8"))
                report = check(server.server_port, templates["invoice"], case["steps"])
                self.assertTrue(report["ok"], report)
            finally:
                server.shutdown()
                thread.join(3)

    def test_import_and_drive_openapi(self):
        spec = draft(self.source, "invoices")["spec"]
        self.store.run("test", "install", {"spec": spec})
        with self.assertRaises(Problem):
            self.store.call("test", "invoices", "POST", "/invoices", {"invoice_id": "I-4"}, None)
        code, obj, _ = self.store.call("test", "invoices", "POST", "/invoices",
                                       {"invoice_id": "I-4", "amount": 170}, None)
        self.assertEqual(code, 201)
        self.assertEqual(obj["status"], "pending")
        self.store.run("test", "transition", {"service":"invoices","id":"I-4","state":"succeeded"})
        self.assertEqual(self.store.call("test", "invoices", "GET", "/invoices/I-4", {}, None)[1],
                         {"invoice_id": "I-4", "amount": 170, "status": "succeeded"})
        self.assertNotIn("invoices", self.store.snapshot("second")["services"])

    def test_markdown_and_static_route_bindings(self):
        spec = draft("## Status API\nGET /users/{name}\nPOST /logs", "test", False)["spec"]
        next(r for r in spec["routes"] if r["method"]=="GET")["body"] = {"who":"{{path.name}}"}
        self.store.run("demo", "install", {"spec": spec})
        result = self.store.call("demo", "test", "GET", "/users/Taylor", {}, None)
        self.assertEqual(result[1], {"who":"Taylor"})
        self.assertEqual(draft("```json\n"+self.source+"\n```")["spec"]["key"], "invoice_id")

    def test_remote_references_and_example_secrets_are_not_copied(self):
        op = {"servers":[{"url":"https://example.invalid"}], "paths":{"/docs":{"post":{
            "requestBody":{"content":{"application/json":{"schema":{"type":"object","properties":{
                "message":{"example":"confidential"},"user":{"$ref":"file:///example.json"}}}}}}}}}}
        result = draft(op)
        self.assertGreater(len(result["warnings"]), 1)
        for token in ("confidential", "example.invalid", "file:///"):
            self.assertNotIn(token, json.dumps(result["spec"]))

    def test_disallow_duplicate_or_escaping_routes(self):
        for slug in ("../x", "../", "a b", "bad/name", "", "/"):
            with self.assertRaises(Problem):
                validate(dict(self.templates["pay"], slug=slug))
        with self.assertRaises(Problem):
            validate(dict(self.templates["pay"], routes=[{"path":"/orders/{foo}", "method":"GET"}]))
        with self.assertRaises(Problem):
            self.store.run("demo", "install", {"spec":self.templates["pay"]})

    def test_variant_and_custom_callback(self):
        spec = dict(self.templates["job"], slug="extract",
                    webhook={"ref":"{{id}}","output":"{{data.result.text}}","token":"{{event_id}}"})
        self.store.run("demo", "install", {"spec":spec})
        self.store.call("demo","extract","POST","/jobs",spec["sample"],None)
        for state in ("running","completed"):
            self.store.run("demo","transition",{"service":"extract","id":"TASK-092","state":state})
        event = self.store.snapshot("demo")["services"]["extract"]["events"][0]
        self.assertEqual(event["body"], {"ref":"TASK-092","output":"Sample document","token":event["event_id"]})

    def test_persist_and_recover_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp)/"session.db")
            store = Store(self.templates, db)
            store.call("room","pay","POST","/orders",self.templates["pay"]["sample"],None)
            store.run("room","transition",{"service":"pay","id":"DEMO-1042","state":"paid","delay":600})
            store.close()
            again = Store(self.templates, db)
            try:
                again.run("room","advance",{"seconds":601})
                self.assertEqual(again.snapshot("room")["services"]["pay"]["client"]["DEMO-1042"]["state"],"paid")
            finally:
                again.close()

    def test_kit_is_independent_and_reexportable(self):
        self.store.run("demo","seed",{"service":"pay","groups":[{"state":"paid","set":{"label":"NOT_SHARED"}}]})
        data = kit(self.store.snapshot("demo")["services"]["pay"]["spec"])
        with zipfile.ZipFile(io.BytesIO(data)) as z, tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(z.testzip())
            self.assertNotIn("mockpier/templates/ship.json", z.namelist())
            self.assertNotIn(b"NOT_SHARED", b"".join(z.read(n) for n in z.namelist()))
            self.assertEqual(hashlib.sha256(z.read("mockpier/templates/pay.json")).hexdigest(),
                             z.read("CONTRACT.sha256").decode().split()[0])
            self.assertEqual(json.loads(z.read("postman_collection.json"))["item"][0]["request"]["method"], "POST")
            z.extractall(tmp)
            # Execute out of tree without the original checkout or external pip packages.
            script = """
import threading
from mockpier.contract import load_templates
from mockpier.server import Server
from mockpier.runner import check
from mockpier.store import Store
from mockpier.bundle import kit
specs=load_templates()
assert list(specs)==['pay']
assert len(kit(specs['pay']))>1000
with Server(0,Store(specs)) as server:
    threading.Thread(target=server.serve_forever, args=(.05,), daemon=True).start()
    try:
        assert check(server.server_port,specs['pay'])['ok']
    finally:
        server.shutdown()
"""
            proc = subprocess.run([sys.executable,"-E","-S","-c",script], cwd=tmp,
                                  capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_packaged_launchers_match_repository(self):
        for file in ("start.cmd", "host.cmd", "start.py", "LICENSE"):
            self.assertEqual((ROOT/file).read_bytes(), (ROOT/"mockpier/kit"/file).read_bytes())
