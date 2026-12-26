"""Exercise a previously unknown collection through import, design and HTTP."""
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from mockpier.client import Client
from mockpier.contract import Problem, load_templates
from mockpier.design import build
from mockpier.importer import draft
from mockpier.runtime import sandbox
from test_onboarding import CLI, ROOT, invoke


SAMPLE = ROOT / "examples/print.sample.json"
RULES = ROOT / "examples/print.rules.json"
PATH = "/v1/print-jobs"


class SampleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pair = json.loads(SAMPLE.read_bytes())
        self.rules = json.loads(RULES.read_bytes())
        self.flow = self.rules["flows"][PATH]

    def design(self, label, **options):
        source = self.root / (label + ".json")
        source.write_text(json.dumps({**self.pair, **self.rules}), encoding="utf-8")
        return build(source, self.root / label, **options)

    def test_draft_is_dynamic_but_the_generated_probe_is_never_acceptance(self):
        self.pair["request"]["headers"] = {"X-Demo": "discard-me"}
        self.pair["response"]["headers"] = {"X-Example": "discard-reply"}
        output = self.root / "draft"
        result = invoke("design", "-", "--out", output, "--install", "--port", "0",
                        input=json.dumps(self.pair).encode())
        self.assertEqual(result.returncode, 2, result.stderr)
        report = json.loads((output / "report.json").read_bytes())
        self.assertEqual(report["verdict"], "REVIEW")
        self.assertEqual(report["tests"], 0)
        self.assertIsNone(report["first_assertion"])
        self.assertTrue(report["sample"]["headers_ignored"])
        self.assertEqual(report["sample"]["bindings"]["data.color"], "color")
        self.assertEqual([r["kind"] for r in report["runs"]], ["smoke", "probe"])
        self.assertTrue(all(r["ok"] for r in report["runs"]))
        self.assertNotIn("installation", report)
        self.assertFalse((output / "partner.zip").exists())
        for f in output.rglob("*.json"):
            for token in (b"PRINT-109", b"discard-me", b"discard-reply"):
                self.assertNotIn(token, f.read_bytes())
        replay = invoke("check", "--spec", output / "templates/partner.json",
                        "--case", output / "sample-probe.json")
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertIn(b"4 checks", replay.stdout)
        with sandbox(load_templates(output / "templates")) as port:
            client = Client(service="partner", port=port)
            for i, color in [(2, True), (3, False)]:
                body = {"job_id": f"J{i}", "copies": i, "color": color}
                self.assertEqual(client.api("POST", PATH, body), (202, {"data": dict(body, status="queued")}))
            data = client.api("GET", PATH + "/J2")[1]["data"]
            self.assertEqual(data["copies"], 2)
            self.assertIs(data["color"], True)
            self.assertEqual(client.api("GET", PATH + "/unknown")[0], 404)

    def test_confirmed_sample_pack_and_controller_import(self):
        report = build(SAMPLE, self.root / "work", brief=RULES)
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["first_assertion"]["step"], "Original print settings survived")
        self.assertEqual(len(report["runs"][-1]["checks"]), 9)
        with zipfile.ZipFile(self.root / "work/press.zip") as archive:
            self.assertNotIn(b"PRINT-109", archive.read("mockpier/templates/press.json"))
            self.assertIn("mockpier/samples.py", archive.namelist())
            archive.extractall(self.root / "partner")
        result = subprocess.run([*CLI, "check", "--local", "--case", "cases/01.json"],
                                cwd=self.root / "partner", capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        with sandbox(load_templates()) as port:
            c = Client(service="press", port=port)
            data = c.command("import", source=self.pair, slug="press")
            self.assertEqual(data["spec"], draft(SAMPLE.read_text(), "press")["spec"])
            self.assertEqual(data["sample"]["state_fields"], ["data.status"])
            self.assertTrue(data["warnings"])
            self.assertNotIn("press", c.snapshot()["services"])

    def test_unmatched_and_ambiguous_fields_stay_visible(self):
        self.pair["request"]["body"]["shop_id"] = "STORE-7"
        sample = draft(self.pair)
        self.assertEqual(sample["spec"]["key"], "mockpier_id")
        self.assertTrue(any("shop_id" in w and "job_id" in w for w in sample["warnings"]))
        self.assertEqual(self.design("key-specified")["verdict"], "PASS")
        target = self.pair["response"]["body"]["data"]
        target["customer_ref"] = "never-copy-this"
        target["color"] = 0  # False and 0 must not count as the same echo.
        data = draft(self.pair)
        self.assertCountEqual(data["sample"]["unmapped"], ["data.customer_ref", "data.color"])
        self.assertNotIn("never-copy-this", json.dumps(data))
        self.assertIsNone(data["spec"]["response"]["data"]["color"])
        self.assertEqual(self.design("mismatch")["verdict"], "FAIL")
        target["color"] = False
        self.rules["tests"][0]["steps"][5]["expect"] = {"code": 200, "body.data.copies": 5}
        pending = self.design("extra")
        self.assertTrue(all(r["ok"] for r in pending["runs"]))
        self.assertEqual(pending["verdict"], "REVIEW")
        self.assertFalse((self.root / "extra/press.zip").exists())

    def test_missing_requirement_and_bad_rules_cannot_ship(self):
        self.flow.pop("read")
        self.assertEqual(self.design("no-read")["verdict"], "REVIEW")
        self.flow["read"] = PATH + "/{id}"
        self.flow["required"]["copies"] = "integer"
        failure = self.design("no-limit")
        self.assertEqual(failure["verdict"], "FAIL")
        self.assertEqual(failure["runs"][-1]["checks"][-1]["status"], 202)
        self.assertIsNone(failure["first_assertion"])
        self.flow["required"]["copies"] = "positive"
        self.flow["states"]["cancelled"] = ["cancelled"]
        failed = self.design("repeat")
        self.assertEqual(failed["verdict"], "FAIL")
        self.assertEqual(failed["runs"][-1]["checks"][-1]["name"], "Reject second cancellation")
        for label in ("no-read", "no-limit", "repeat"):
            self.assertFalse((self.root / label / "press.zip").exists())

    def test_agent_can_send_just_the_rules_without_rewriting_the_original_sample(self):
        result = invoke("design", SAMPLE, "--brief", "-", "--out", self.root / "inline",
                        input=RULES.read_bytes())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "inline/press.zip").is_file())
        invalid = invoke("design", "-", "--brief", "-", "--out", self.root / "duplicate", input=b"{}")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn(b"stdin", invalid.stderr)
        self.pair["request"]["headers"] = {"X-Test": "ignore"}
        self.assertEqual(self.design("headers")["verdict"], "REVIEW")

    def test_wrong_foreign_key_cannot_pass_as_the_job_id(self):
        self.pair["request"]["body"]["shop_id"] = "SHOP-9"
        self.flow["key"] = "shop_id"
        result = self.design("wrong-key")
        self.assertEqual(result["verdict"], "FAIL")
        self.assertTrue(result["runs"][1]["ok"])  # Synthetic probes cannot detect the business ID.
        self.assertEqual(result["runs"][2]["checks"][-1]["name"], "Queue color copies")
        self.assertFalse((self.root / "wrong-key/press.zip").exists())

    def test_fail_closed_on_unsupported_or_conflicting_samples(self):
        for change in [{"method": "GET"}, {"path": "https://example.invalid/v1/jobs"},
                       {"path": "/print?raw=1"}, {"body": {"lines": [1]}}]:
            with self.subTest(change=change), self.assertRaises(Problem):
                draft({**self.pair, "request": {**self.pair["request"], **change}})
        with self.assertRaises(Problem):
            draft({**self.pair, "response": {"status": 204, "body": {"ok": True}}})
        for label, changes in [("status", {"initial": "done"}), ("key", {"key": "copies"}),
                               ("override", {"response": {"ok": True}})]:
            self.rules["flows"][PATH] = {**self.flow, **changes}
            with self.subTest(label=label), self.assertRaises(Problem):
                self.design(label)
