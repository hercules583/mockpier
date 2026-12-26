"""Exercise a disposable persistent host through ordinary HTTP, outside the SDK."""
import http.client
import json
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-E", "-S", "-m", "mockpier"]


def run(*args, cwd=ROOT, **kwargs):
    return subprocess.run([*CLI, *args], cwd=cwd, capture_output=True, timeout=30,
                          check=True, **kwargs).stdout


@contextmanager
def host(folder, port=0):
    proc = subprocess.Popen([*CLI, "host", "--data", folder, "--port", str(port)],
                            cwd=ROOT, stdout=subprocess.PIPE)
    try:
        line = proc.stdout.readline().decode()
        if "persistent" not in line:
            raise RuntimeError("Host failed to start")
        actual = urlsplit(line.split()[2]).port
        ready = json.loads(run("status", "--port", str(actual), "--wait", "5"))
        if not ready["ready"] or not ready["persistent"]:
            raise RuntimeError("Expected a persistent host")
        yield actual
    finally:
        proc.terminate()
        proc.communicate(timeout=8)


def call(port, method, path, expected, body=None, *, base='/s/demo/seats', key=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        payload = json.dumps(body) if body else None
        headers = {"Content-Type": "application/json"}
        if key is not None:
            headers["Idempotency-Key"] = key
        conn.request(method, base + path, payload, headers)
        reply = conn.getresponse()
        result = json.loads(reply.read())
        if reply.status != expected:
            raise AssertionError((method, path, expected, reply.status, result))
        return result
    finally:
        conn.close()


def measure(root):
    payload = (ROOT / "examples/seats.design.json").read_bytes()
    timings = []
    with host(root) as port:
        for i in range(5):
            output = root / str(i)
            started = time.monotonic()
            run("design", "-", "--out", output, "--install", "--port", str(port), input=payload)
            report = json.loads((output / "report.json").read_bytes())
            if report["installation"] != ("installed" if i == 0 else "reused"):
                raise AssertionError(report["installation"])
            workshop = f"workshop-{i}"
            call(port, "POST", "/workshops", 201, {"workshop_id": workshop, "capacity": 6})
            opened = call(port, "POST", f"/workshops/{workshop}/open", 200)
            if opened["status"] != "open" or opened["capacity"] != 6:
                raise AssertionError(opened)
            timings.append([report["first_assertion"]["ms"], round((time.monotonic() - started) * 1000, 2)])

        def book(key, seats, expected):
            call(port, "POST", "/bookings", expected,
                 {"workshop_id": workshop, "booking_id": key, "seats": seats})

        book("first", 4, 201)
        book("next", 3, 409)
        call(port, "GET", "/bookings/next", 404)
        cancelled = call(port, "POST", "/bookings/first/cancel", 200)
        if cancelled["status"] != "cancelled":
            raise AssertionError(cancelled)
        book("next", 6, 201)
        book("over", 1, 409)

    with host(root, port) as restarted:
        booking = call(restarted, "GET", "/bookings/next", 200)
        if restarted != port or booking != {"booking_id": "next", "seats": 6, "status": "reserved"}:
            raise AssertionError("Booking was not restored at the original URL")
    partner = root / "partner"
    with zipfile.ZipFile(output / "seats.zip") as archive:
        archive.extractall(partner)
    run("check", "--local", "--case", "cases/01.json", cwd=partner)
    return {"columns_ms": ["first_assertion", "start_to_http_readback"],
            "runs": timings, "median_ms": [statistics.median(col) for col in zip(*timings)],
            "capacity": "passed", "restart": "passed", "offline_replay": "passed"}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(measure(Path(folder)), indent=2))
