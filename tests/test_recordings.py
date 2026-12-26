"""Real HTTP, different create/read envelopes and negative controls for issued IDs."""
import concurrent.futures
import copy
import json
import secrets
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from examples.merchant import Receiver
from mockpier.client import Client
from mockpier.contract import Problem, validate
from mockpier.design import build, prepare
from mockpier.evidence import exercise
from mockpier.importer import draft
from mockpier.runtime import running, sandbox
from test_onboarding import CLI, ROOT, invoke


DIR = ROOT / "examples/transfers"
HAR = DIR / "transfer.har"
POSTMAN = DIR / "transfer.postman_collection.json"
RULES = DIR / "rules.json"
CREATE = "/v2/transfers"
LOOKUP = "/v2/requests/"


class RecordingTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = json.loads(HAR.read_bytes())
        self.rules = json.loads(RULES.read_bytes())
        self.steps = self.rules["tests"][0]["steps"]
        self.flow = self.rules["flows"][CREATE]

    def run_case(self, folder, verdict):
        source, brief = self.root / "capture.har", self.root / "rules.json"
        source.write_text(json.dumps(self.data), encoding="utf-8")
        brief.write_text(json.dumps(self.rules), encoding="utf-8")
        result = build(source, self.root / folder, brief=brief)
        self.assertEqual(result["verdict"], verdict, result["warnings"])
        self.assertEqual((self.root / folder / "books.zip").exists(), verdict == "PASS")
        return result

    def test_har_postman_and_relative_pair_infer_identical_stateful_routes(self):
        posts, reads = self.data["log"]["entries"]
        pair = {"request": {"method": "POST", "path": CREATE,
                            "body": json.loads(posts["request"]["postData"]["text"])},
                "response": {"status": 202, "body": json.loads(posts["response"]["content"]["text"])},
                "lookup": {"request": {"method": "GET", "path": LOOKUP + "T-881"},
                           "response": {"status": 200, "body": json.loads(reads["response"]["content"]["text"])}}}
        posts["request"]["headers"] = [{"name": "User-Agent", "value": "fictional-agent"}]
        reads["response"]["headers"] = [{"name": "Server", "value": "fictional-server"}]
        base = draft(self.data)
        self.assertNotIn("fictional-", json.dumps(base))
        self.assertEqual(base["spec"], draft(pair)["spec"])
        self.assertEqual(base["spec"], draft(POSTMAN.read_text())["spec"])
        self.assertEqual(base["sample"]["bindings"]["read.data.destination"], "to_branch")
        self.assertNotIn("key", base["spec"])
        self.assertEqual(base["spec"]["read"], LOOKUP + "{id}")
        report = build(HAR, self.root / "draft", install=True, port=0)
        self.assertEqual(report["verdict"], "REVIEW")
        self.assertIsNone(report["first_assertion"])
        self.assertEqual(report["tests"], 0)
        self.assertNotIn("installation", report)
        self.assertFalse((self.root / "draft/partner.zip").exists())
        self.assertTrue(all(r["ok"] for r in report["runs"]))
        for path in (self.root / "draft").rglob("*.json"):
            for literal in (b"BK-811", b"EAST", b"T-881", b"library.invalid"):
                self.assertNotIn(literal, path.read_bytes())

    def test_postman_rules_on_stdin_and_replay_from_zip(self):
        out = self.root / "run"
        result = invoke("design", POSTMAN, "--brief", "-", "--out", out, input=RULES.read_bytes())
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((out / "report.json").read_bytes())
        self.assertEqual(report["first_assertion"]["step"], "First destination and count survive retries")
        self.assertEqual(report["sample"]["format"], "postman")
        self.assertEqual(len(report["runs"][-1]["checks"]), 10)
        partner = self.root / "partner"
        with zipfile.ZipFile(out / "books.zip") as archive:
            archive.extractall(partner)
            self.assertIn("mockpier/recordings.py", archive.namelist())
            self.assertNotIn(b"mp-", archive.read("cases/01.json"))
            collection = json.loads(archive.read("postman_collection.json"))
            self.assertIn("{{mockpierId}}", collection["item"][1]["request"]["url"])
            code = "\n".join(collection["item"][0]["event"][0]["script"]["exec"])
            self.assertIn("transferId", code)
        for _ in range(2):
            res = subprocess.run([*CLI, "check", "--local", "--case", "cases/01.json"],
                                 cwd=partner, capture_output=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(b"10 checks", res.stdout)

    def test_ambiguous_values_wrong_alias_and_invalid_dispatch(self):
        entry = self.data["log"]["entries"][0]["request"]["postData"]
        entry["text"] = entry["text"].replace("EAST", "BK-811")
        result = self.data["log"]["entries"][1]["response"]["content"]
        result["text"] = result["text"].replace("EAST", "BK-811")
        info = draft(self.data)["sample"]
        self.assertEqual(info["ambiguous"]["read.data.ref"], ["book_code", "to_branch"])
        aliases = {"read.data.ref": "to_branch", "read.data.destination": "book_code"}
        self.flow["aliases"] = aliases
        failed = self.run_case("swapped", "FAIL")
        self.assertTrue(failed["runs"][1]["ok"])
        self.assertEqual(failed["runs"][-1]["checks"][-1]["name"], self.steps[5]["name"])
        self.flow["aliases"] = {"read.data.ref": "book_code", "read.data.destination": "to_branch"}
        self.run_case("resolved", "PASS")
        self.flow["states"]["sent"] = ["sent"]
        failure = self.run_case("twice", "FAIL")
        self.assertEqual(failure["runs"][-1]["checks"][-1]["name"], "Block repeat dispatch")

    def test_status_or_repeating_example_values_cannot_confirm_renames(self):
        self.data = json.loads(json.dumps(self.data).replace("EAST", "BK-811"))
        self.flow["aliases"] = {"read.data.ref": "to_branch", "read.data.destination": "book_code"}
        self.steps[:] = [self.steps[1], self.steps[5]]
        self.steps[-1]["expect"] = {"body.data.state": "queued"}
        result = self.run_case("state", "REVIEW")
        self.assertEqual(result["sample"]["unverified_aliases"],
                         ["read.data.count", "read.data.destination", "read.data.ref"])
        self.steps[0]["body"] = {"book_code": "BK-811", "to_branch": "BK-811", "units": 3}
        self.steps[-1]["expect"] = {"body.data.ref": "BK-811", "body.data.destination": "BK-811",
                                    "body.data.count": 3}
        self.run_case("repeated", "REVIEW")
        self.steps[0]["body"] = {"book_code": "X", "to_branch": "X", "units": 1}
        self.steps[-1]["expect"] = {"body.data.ref": "X", "body.data.destination": "X", "body.data.count": 1}
        result = self.run_case("ambiguous", "REVIEW")
        self.assertEqual(result["sample"]["unverified_aliases"], ["read.data.destination", "read.data.ref"])
        self.flow["aliases"] = {"read.data.ref": "book_code", "read.data.destination": "to_branch"}
        self.steps[0]["body"]["to_branch"] = "Y"
        self.steps[-1]["expect"]["body.data.destination"] = "Y"
        self.assertFalse(self.run_case("distinct", "PASS")["sample"]["unverified_aliases"])

    def test_capture_syntax_is_checked_and_values_are_local_to_one_case(self):
        for i, patch in enumerate([{"captures": "typo"}, {"capture": {"ticket": "body.invalid"}},
                                   {"capture": "bad.path"}]):
            previous = copy.deepcopy(self.steps[1])
            self.steps[1].update(patch)
            failure = self.run_case(f"invalid-{i}", "FAIL")
            self.assertEqual(len(failure["runs"][-1]["checks"]), 2)
            self.steps[1] = previous
        self.steps[4]["capture"] = "first"
        self.assertIn("Duplicate capture", self.run_case("duplicate", "FAIL")["runs"][-1]["checks"][-1]["message"])
        self.steps[4]["capture"] = "second"
        self.rules["tests"].append({"name": "unknown", "steps": [self.steps[5]]})
        failure = self.run_case("unknown", "FAIL")
        self.assertIn("Unknown capture", failure["runs"][-1]["checks"][-1]["message"])

    def test_capture_id_or_create_state_alone_cannot_authorize_a_kit(self):
        self.steps[:] = [self.steps[1], self.steps[5]]
        self.steps[-1]["expect"] = {"code": 200, "body.data.number": "${first}"}
        review = self.run_case("only-id", "REVIEW")
        self.assertIsNone(review["first_assertion"])
        self.steps[0]["expect"]["body.receipt.status"] = "queued"
        self.assertTrue(self.run_case("create-only", "REVIEW")["warnings"])
        self.steps[1]["request"][1] = LOOKUP + "T-881"
        failure = self.run_case("fixed-id", "FAIL")
        self.assertEqual(failure["runs"][-1]["checks"][-1]["status"], 404)

    def test_guard_against_incomplete_or_conflicting_traces(self):
        for case in ("origin", "id", "query", "auth", "extra", "status", "type"):
            data = copy.deepcopy(self.data)
            first, second = data["log"]["entries"]
            if case == "origin":
                second["request"]["url"] = "https://other.invalid/moves/T-881"
            elif case == "id":
                second["request"]["url"] += "0"
            elif case == "query":
                first["request"]["url"] += "?ignore=test"
            elif case == "auth":
                first["request"]["headers"] = [{"name": "Authorization", "value": "synthetic"}]
            elif case == "extra":
                data["log"]["entries"].append(second)
            elif case == "status":
                second["response"]["status"] = 404
            elif case == "type":
                first["request"]["postData"]["text"] = '{"units":[1]}'
            with self.subTest(case=case), self.assertRaises(Problem):
                draft(data)
        self.flow["aliases"] = {"read.data.count": "book_code"}
        with self.assertRaisesRegex(Problem, "Alias"):
            self.run_case("wrong-type", "FAIL")
        spec = prepare(HAR, RULES)[0]
        spec["create_response"]["receipt"]["transferId"] = "STATIC"
        with self.assertRaisesRegex(Problem, "server_id"):
            validate(spec)

    def test_use_original_export_with_unrelated_entries(self):
        for key, data in (("entries", self.data), ("item", json.loads(POSTMAN.read_bytes()))):
            records = data["log"] if key == "entries" else data
            post, get = records[key]
            other = {"request": {"url": "https://ignored.invalid/nonessential"},
                     "event": [{"script": {"exec": ["never-run"]}}]}
            records[key] = [other, post, other, get]
            self.data = data
            self.rules["entries"] = [2, 4]
            report = self.run_case("subset-" + key, "PASS")
            self.assertEqual(report["sample"]["selected_entries"], [2, 4])
            self.assertEqual(report["sample"]["skipped_entries"], [1, 3])
            for path in (self.root / ("subset-" + key)).rglob("*.json"):
                self.assertNotIn(b"ignored.invalid", path.read_bytes())
                self.assertNotIn(b"never-run", path.read_bytes())
            for bad in ([4, 2], [1, 4], [2, 2], [0, 4], [2, 5], [True, 4], None):
                self.rules["entries"] = bad
                with self.subTest(entries=bad), self.assertRaises(Problem):
                    self.run_case("bad-" + key, "FAIL")

    def test_malformed_exports_and_status_routes_are_not_id_evidence(self):
        self.data["log"]["entries"][1]["request"]["url"] = "https://library.invalid/v2/requests/queued"
        for data in ({"log": []}, {"item": [{"response": [None]}, {}], "info": {}}, self.data):
            with self.subTest(data=data), self.assertRaises(Problem):
                draft(data)

    def test_concurrent_idempotency_seed_and_regression_extraction(self):
        spec = prepare(HAR, RULES)[0]
        with sandbox({"books": spec}) as port:
            c = Client(service="books", port=port)
            sample = {"book_code": "CODE", "to_branch": "Annex", "units": 13}

            def create(token):
                code, body = c.api("POST", CREATE, sample, token)
                self.assertEqual(code, 202)
                return body["receipt"]["transferId"]

            with concurrent.futures.ThreadPoolExecutor(5) as pool:
                ids = list(pool.map(create, ["same"] * 6 + [None] * 6))
            self.assertEqual(len(set(ids[:6])), 1)
            self.assertEqual(len(set(ids)), 7)
            self.assertEqual(len(c.service_data()["items"]), 7)
            self.assertEqual(c.api("POST", CREATE, dict(sample, transferId="forced"))[0], 422)
            self.assertEqual(c.api("GET", LOOKUP + "forced")[0], 404)
            self.assertEqual(c.api("POST", LOOKUP + ids[0] + "/send")[0], 200)
            replay = c.command("case", id=ids[0])
            self.assertTrue(replay["result"]["ok"])
            self.assertNotIn(ids[0], json.dumps(replay["case"]))
            rows = c.seed("queued", count=2)
            self.assertNotEqual(rows[0]["data"]["number"], rows[1]["data"]["number"])

    def test_receiver_counter_uses_the_issued_id(self):
        spec = prepare(HAR, RULES, "pay")[0]
        key = secrets.token_hex(16)
        with running(Receiver(key)) as port:
            base = f"http://127.0.0.1:{port}"
            report = exercise(spec, sink_url=base + "/hook", observe_url=base + "/orders/{id}",
                              state="sent", secret=key, settle_ms=0)
            self.assertEqual(report["verdict"], "PASS", report)
            self.assertEqual(report["delta"], 1)
            self.assertEqual(report["http"], [204, 204, 204])
