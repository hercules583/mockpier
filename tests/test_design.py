import concurrent.futures
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from mockpier.client import Client
from mockpier.contract import Problem, load_templates, validate
from mockpier.design import build, prepare
from mockpier.runtime import running, sandbox
from mockpier.store import Store
from mockpier.server import Server
from test_onboarding import CLI, ROOT, invoke


CHECKOUT = ROOT / "examples/checkout.design.json"
OPENAPI = ROOT / "examples/checkout.openapi.json"


class DesignTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "work"

    def test_generated_kit_executes_the_same_refund_journey_offline(self):
        report = build(CHECKOUT, self.out)
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual([len(run["checks"]) for run in report["runs"]], [17, 4, 14])
        with zipfile.ZipFile(self.out / "checkout.zip") as z:
            self.assertEqual(len(json.loads(z.read("postman_collection.json"))["item"]), 4)
            self.assertIn("REPLAY.txt", z.namelist())
            z.extractall(self.root / "partner")
        process = subprocess.run([*CLI, "check", "--local", "--case", "cases/02.json"],
                                 cwd=self.root / "partner", capture_output=True, timeout=30)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn(b"14 checks", process.stdout)

    def test_openapi_second_pair_is_dynamic_even_if_foreign_id_comes_first(self):
        api = json.loads(OPENAPI.read_bytes())
        schema = api["paths"]["/refunds"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        schema["properties"] = {"payment_id": {"type": "string"}, **schema["properties"]}
        testfile = self.root / "api.json"
        testfile.write_text(json.dumps(api), encoding="utf-8")
        report = build(testfile, self.out)
        self.assertEqual(report["verdict"], "REVIEW")
        self.assertEqual(report["tests"], 0)
        with sandbox(load_templates(self.out / "templates")) as port:
            api = Client(service="partner", port=port)
            payment = {"payment_id": "P123", "amount": 8900}
            refund = {"payment_id": "P123", "refund_id": "R001", "amount": 1900}
            self.assertEqual(api.api("POST", "/payments", payment)[0], 201)
            self.assertEqual(api.api("POST", "/refunds", refund)[0], 201)
            self.assertEqual(api.api("GET", "/refunds/R001"), (200, dict(refund, status="pending")))
            self.assertEqual(api.api("GET", "/refunds/R999")[0], 404)
            api.transition("R001", "succeeded", resource="refunds", delay=600, copies=3)
            api.advance(700)
            self.assertEqual(api.service_data()["resources"]["refunds"]["client"]["R001"]["writes"], 1)
            self.assertEqual(api.api("GET", "/payments/P123")[1]["status"], "pending")

    def test_competing_partial_refunds_cannot_overspend(self):
        spec = prepare(CHECKOUT)[0]
        with sandbox({"checkout": spec}) as port:
            client = Client(service="checkout", port=port)
            client.api("POST", "/payments", {"payment_id": "P1", "amount": 100})
            client.transition("P1", "paid")
            def attempt(index):
                return client.api("POST", "/refunds", {"payment_id": "P1",
                                  "refund_id": "R" + str(index), "amount": 60})[0]
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                codes = list(pool.map(attempt, range(8)))
            self.assertEqual(codes.count(201), 1)
            self.assertEqual(codes.count(409), 7)
            self.assertEqual(len(client.service_data()["resources"]["refunds"]["items"]), 1)

    def test_reject_unknown_or_ambiguous_cross_resource_rules(self):
        spec = prepare(CHECKOUT)[0]
        spec["links"]["refunds"]["typo"] = 1
        with self.assertRaises(Problem):
            validate(spec)
        spec = prepare(CHECKOUT)[0]
        spec["resources"]["refunds"]["read"] = "/payments/{id}"
        with self.assertRaises(Problem):
            validate(spec)

    def test_design_checks_before_install_and_never_replaces_a_service(self):
        with running(Server(0, Store(load_templates(), str(self.root / "db")))) as port:
            data = json.loads(CHECKOUT.read_bytes())
            data["tests"][1]["steps"][7]["expect"]["code"] = 200
            brief = self.root / "fails.json"
            brief.write_text(json.dumps(data), encoding="utf-8")
            failed = build(brief, self.out, install=True, port=port)
            self.assertEqual(failed["verdict"], "FAIL")
            self.assertFalse((self.out / "checkout.zip").exists())
            master = Client(port=port, service="checkout")
            self.assertNotIn("checkout", master.snapshot()["services"])
            approved = build(CHECKOUT, self.root / "reviewed", install=True, port=port)
            self.assertEqual(approved["base"], master.base_url)
            with master.isolated() as fork:
                self.assertEqual(fork.service_data()["spec"]["slug"], "checkout")
                self.assertTrue(fork.command("check")["ok"])
            reused = build(CHECKOUT, self.root / "identical", install=True, port=port)
            self.assertEqual(reused["installation"], "reused")
            with self.assertRaises(Problem):
                build(ROOT / "examples/approval.design.json", self.root / "clash",
                      slug="checkout", install=True, port=port)

    def test_api_plus_business_brief_and_nonpayment_application(self):
        merged = build(OPENAPI, self.out, brief=CHECKOUT)
        self.assertTrue(all(r["ok"] for r in merged["runs"]))
        self.assertEqual(merged["verdict"], "REVIEW")
        approved = build(ROOT / "examples/approval.design.json", self.root / "review")
        self.assertEqual(approved["verdict"], "PASS")
        self.assertEqual(len(approved["runs"][1]["checks"]), 7)

    def test_invalid_case_cannot_silently_pass_with_generated_checks(self):
        source = self.root / "case.json"
        source.write_text('{"service":"pay","steps":null}', encoding="utf-8")
        result = invoke("check", "--local", "--case", source)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"PASS", result.stdout)

    def test_false_positive_matrix_cannot_install_or_export(self):
        source = json.loads((ROOT / "examples/seats.design.json").read_bytes())
        early = source["tests"][0]["steps"][0]
        with running(Server(0, Store(load_templates(), str(self.root / "db")))) as port:
            for label, steps, expected in [
                ("typo", [{"request": ["GET", "/bokings/B404"], "expect": {"code": 404}}], "FAIL"),
                ("status", [early], "REVIEW"),
                ("absent", [], "REVIEW"),
                ("literal", [dict(early, expect={"body.banner": "Ready"})], "REVIEW"),
                ("question", source["tests"][0]["steps"], "REVIEW"),
            ]:
                with self.subTest(label=label):
                    data = json.loads(json.dumps(source))
                    data["tests"] = [{"name": label, "steps": steps}] if steps else []
                    if label == "literal":
                        data["flows"]["/workshops"]["response"]["banner"] = "Ready"
                    if label == "question":
                        data["questions"] = ["Do group sizes have a minimum?"]
                    folder = self.root / label
                    proc = invoke("design", "-", "--install", "--port", str(port), "--out", str(folder),
                                  input=json.dumps(data).encode())
                    self.assertEqual(proc.returncode, 1 if expected == "FAIL" else 2, proc.stderr)
                    report = json.loads((folder / "report.json").read_bytes())
                    self.assertEqual(report["verdict"], expected)
                    if label != "question":
                        self.assertIsNone(report["first_assertion"])
                    self.assertFalse((folder / "seats.zip").exists())
                    self.assertNotIn("seats", Client(port=port).snapshot()["services"])
            static_file = self.root / "static.txt"
            static_file.write_text("GET /bookings/{id}", encoding="utf-8")
            static = build(static_file, self.root / "static", install=True, port=port)
            self.assertEqual(static["verdict"], "REVIEW")
            self.assertFalse((self.root / "static/partner.zip").exists())
            self.assertNotIn("partner", Client(port=port).snapshot()["services"])

    def test_nested_values_require_exact_types_and_non_null_evidence(self):
        data = json.loads((ROOT / "examples/approval.design.json").read_bytes())
        flow = data["flows"]["/submissions"]
        flow["response"] = {"rows": [{"tag": "ok", "result": "{{input.accepted}}"}]}
        for label, value, expected, verdict in [
            ("boolean", True, 1, "FAIL"), ("integer", 1, 1.0, "FAIL"),
            ("missing", None, None, "REVIEW"), ("empty", {"a": [None]}, {"a": [None]}, "REVIEW"),
            ("false", False, False, "PASS"), ("zero", 0, 0, "PASS")
        ]:
            with self.subTest(label=label):
                body = {"ticket": "NEW", "pages": 3}
                if value is not None:
                    body["accepted"] = value
                step = {"request": ["POST", "/submissions"], "body": body,
                        "expect": {"body.rows": [{"tag": "ok", "result": expected}]}}
                data["tests"] = [{"name": label, "steps": [step]}]
                path = self.root / (label + ".json")
                path.write_text(json.dumps(data), encoding="utf-8")
                result = build(path, self.root / label)
                self.assertEqual(result["verdict"], verdict)
                self.assertEqual(result["first_assertion"] is not None, verdict == "PASS")
                self.assertEqual((self.root / label / "approval.zip").exists(), verdict == "PASS")

    def test_custom_host_postman_and_no_permanent_install_into_a_lease(self):
        with running(Server(0, Store(load_templates(), str(self.root / "db")))) as port:
            source = ROOT / "examples/approval.design.json"
            parent = Client("press", "approval", port)
            report = build(source, self.out, port=port, room=parent.room, install=True)
            self.assertEqual(report["base"], parent.base_url)
            workspace = json.loads((self.out / "postman.json").read_bytes())
            status, live = parent._request("GET", "/api/press/postman/approval")
            self.assertEqual(status, 200)
            for data in (workspace, live):
                self.assertEqual(data["variable"][0]["value"], parent.base_url)
            with zipfile.ZipFile(self.out / "approval.zip") as archive:
                standalone = json.loads(archive.read("postman_collection.json"))
                self.assertEqual(standalone["variable"][0]["value"], "http://127.0.0.1:7319/s/demo/approval")
            with parent.isolated() as lease:
                with self.assertRaisesRegex(Problem, "expire"):
                    build(CHECKOUT, self.root / "lease", port=port, room=lease.room, install=True)
                self.assertNotIn("checkout", lease.snapshot()["services"])

    def test_capacity_journey_and_failed_cancellation_rule(self):
        source = (ROOT / "examples/seats.design.json").read_bytes()
        proc = invoke("design", "-", "--out", str(self.out), input=source)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((self.out / "report.json").read_bytes())
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["first_assertion"]["step"], "Open enrolment")
        self.assertGreater(report["first_assertion"]["ms"], 0)
        self.assertEqual(report["runs"][1]["checks"][-1]["status"], 409)
        broken = json.loads(source)
        del broken["flows"]["/bookings"]["link"]["exclude"]
        path = self.root / "broken.json"
        path.write_text(json.dumps(broken), encoding="utf-8")
        failed = build(path, self.root / "broken")
        self.assertEqual(failed["verdict"], "FAIL")
        self.assertEqual(failed["runs"][1]["checks"][-1]["name"], "Reserve all six")
        self.assertEqual(failed["runs"][1]["checks"][-1]["status"], 409)
