"""Test issued IDs outside the SDK on a disposable, persistent loopback host."""
import concurrent.futures
import json
import statistics
import subprocess
import tempfile
import time
import zipfile
from functools import partial
from pathlib import Path

from measure_seats import CLI, ROOT, call, host, run

DIR = ROOT / "examples/transfers"
HAR, POSTMAN = DIR / "transfer.har", DIR / "transfer.postman_collection.json"
RULES = DIR / "rules.json"
BASE = "/s/branch-west/books"
CREATE = "/v2/transfers"
LOOKUP = "/v2/requests/"


def measure(root):
    times = []
    ids = set()
    with host(root) as port:
        install = ["--port", str(port), "--room", "branch-west", "--install"]
        request = partial(call, port, base=BASE)
        for i in range(5):
            out = root / f"run-{i}"
            start = time.monotonic()
            run("design", HAR if i % 2 == 0 else POSTMAN, "--brief", RULES, "--out", out, *install)
            report = json.loads((out / "report.json").read_bytes())
            if report["base"] != f"http://127.0.0.1:{port}{BASE}" or report["installation"] != (
                    "reused" if i else "installed"):
                raise AssertionError("Wrong address or previous definition was replaced")
            order = {"book_code": f"Index-{i}", "to_branch": "Annex", "units": 11 + i}
            retry_key = f"worker-{i}"
            issued = request("POST", CREATE, 202, order, key=retry_key)["receipt"]["transferId"]
            if not issued or issued in ids:
                raise AssertionError("Missing or reused number")
            ids.add(issued)
            record = request("GET", LOOKUP + issued, 200)["data"]
            if record != {"number": issued, "ref": f"Index-{i}", "destination": "Annex",
                          "count": 11 + i, "state": "queued"}:
                raise AssertionError(record)
            times.append([report["first_assertion"]["ms"], round((time.monotonic() - start) * 1000, 2)])

        def retry(_):
            return request("POST", CREATE, 202, order, key=retry_key)["receipt"]["transferId"]

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            if set(pool.map(retry, range(8))) != {issued}:
                raise AssertionError("Retries issued extra numbers")
        request("POST", CREATE, 409, dict(order, units=22), key=retry_key)
        request("GET", LOOKUP + "T-881", 404)

        broken = json.loads(RULES.read_bytes())
        broken["flows"][CREATE]["states"]["sent"] = ["sent"]
        dest = root / "broken"
        result = subprocess.run([*CLI, "design", HAR, "--brief", "-", "--out", dest, "--slug", "broken",
                                 *install], cwd=ROOT, input=json.dumps(broken).encode(), capture_output=True, timeout=30)
        rejected = json.loads((dest / "report.json").read_bytes())
        last = rejected["runs"][-1]["checks"][-1]
        if (result.returncode != 1 or rejected["verdict"] != "FAIL" or (dest / "broken.zip").exists()
                or last.get("status") != 200 or last["name"] != "Block repeat dispatch"):
            raise AssertionError(rejected)
        call(port, "POST", CREATE, 404, order, base="/s/branch-west/broken")

        def control(operation, **fields):
            return json.loads(run("do", operation, json.dumps(fields), "--room", "branch-west",
                                  "--port", str(port), "--service", "books"))

        control("transition", id=issued, state="sent", copies=3, delay=3600)
        snapshot = control("inspect")
        if len(snapshot["jobs"]) != 3 or len(snapshot["items"]) != 5:
            raise AssertionError("Unexpected pending work or duplicate records")

    with host(root, port) as restarted:
        if restarted != port or retry(None) != issued:
            raise AssertionError("Original URL or idempotency key did not survive restart")
        if request("GET", LOOKUP + issued, 200)["data"] != dict(record, state="sent"):
            raise AssertionError("Original record lost")
        if len(control("inspect")["jobs"]) != 3:
            raise AssertionError("Queue lost after restart")
        control("advance", seconds=3601)
        after = control("inspect")
        if after["jobs"] or after["metrics"]["sent"] != 3 or after["client"][issued]["writes"] != 1:
            raise AssertionError("Expected three deliveries and one simulated receiver write")
    with zipfile.ZipFile(out / "books.zip") as archive:
        archive.extractall(root / "partner")
    run("check", "--local", "--case", "cases/01.json", cwd=root / "partner")
    return {"columns_ms": ["first_assertion", "start_to_external_lookup"], "runs": times,
            "median_ms": [statistics.median(c) for c in zip(*times)], "invalid_rule": last["message"],
            "orders": len(ids), "parallel_retries": 8, "deliveries": 3, "writes": 1,
            "restart": "passed", "offline_replay": "passed"}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(measure(Path(temp)), indent=2))
