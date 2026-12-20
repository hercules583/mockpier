"""Independent print client. No SDK or template lookup, only local disposable data."""
import json
import statistics
import subprocess
import tempfile
import time
import zipfile
from functools import partial
from pathlib import Path

from measure_seats import CLI, ROOT, call, host, run

SAMPLE = ROOT / "examples/print.sample.json"
RULES = ROOT / "examples/print.rules.json"
PATH = "/v1/print-jobs"
BASE = "/s/print-ci/press"


def measure(root):
    timings = []
    with host(root) as port:
        request = partial(call, port, base=BASE)
        for i in range(5):
            output = root / f"build-{i}"
            started = time.monotonic()
            run("design", SAMPLE, "--brief", RULES, "--out", output,
                "--install", "--room", "print-ci", "--port", str(port))
            report = json.loads((output / "report.json").read_bytes())
            postman = json.loads((output / "postman.json").read_bytes())
            target = f"http://127.0.0.1:{port}{BASE}"
            if report["base"] != target or postman["variable"][0]["value"] != target:
                raise AssertionError("Workspace and host addresses differ")
            if report["installation"] != ("installed" if i == 0 else "reused"):
                raise AssertionError(report["installation"])
            original = {"job_id": f"external-{i}", "copies": 13 + i, "color": bool(i % 2)}
            lookup = PATH + "/" + original["job_id"]
            request("POST", PATH, 202, original)
            request("POST", PATH, 409, dict(original, copies=99))
            received = request("GET", lookup, 200)["data"]
            if received != dict(original, status="queued") or received["color"] is not original["color"]:
                raise AssertionError(received)
            timings.append([report["first_assertion"]["ms"], round((time.monotonic() - started) * 1000, 2)])

        request("POST", PATH, 422, dict(original, job_id="zero", copies=0))
        request("GET", PATH + "/zero", 404)
        request("POST", lookup + "/cancel", 200)
        request("POST", lookup + "/cancel", 409)

        bad = json.loads(RULES.read_bytes())
        bad["flows"][PATH]["required"]["copies"] = "integer"
        broken = root / "broken"
        result = subprocess.run([*CLI, "design", "-", "--out", broken, "--install", "--room", "print-ci",
                                 "--port", str(port), "--slug", "broken"], cwd=ROOT, timeout=30,
                                input=json.dumps({**json.loads(SAMPLE.read_bytes()), **bad}).encode(),
                                capture_output=True)
        failure = json.loads((broken / "report.json").read_bytes())
        last = failure["runs"][-1]["checks"][-1]
        if (result.returncode != 1 or failure["verdict"] != "FAIL" or last["status"] != 202
                or last["name"] != "Reject zero copies" or (broken / "broken.zip").exists()):
            raise AssertionError(failure)
        call(port, "POST", PATH, 404, original, base="/s/print-ci/broken")

    with host(root, port) as restarted:
        record = call(restarted, "GET", lookup, 200, base=BASE)["data"]
        if restarted != port or record != dict(original, status="cancelled") or record["color"] is not False:
            raise AssertionError("Cancelled job was not restored at the original address")

    with zipfile.ZipFile(output / "press.zip") as kit:
        kit.extractall(root / "partner")
    run("check", "--local", "--case", "cases/01.json", cwd=root / "partner")
    return {"columns_ms": ["first_assertion", "start_to_independent_readback"],
            "runs": timings, "median_ms": [statistics.median(col) for col in zip(*timings)],
            "invalid_rule": last["message"], "restart": "passed", "offline_replay": "passed"}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(measure(Path(folder)), indent=2))
