"""An independent, synthetic merchant. No merchant SDK or production credentials."""
import hashlib
import hmac
import http.server
import json
import os
import re
import sys
import threading
import time


class Merchant(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end(self, code):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        match = re.fullmatch(r"/orders/([A-Za-z0-9_-]+)", self.path)
        if not match:
            return self.end(404)
        with self.server.lock:
            state = self.server.ledger.get(match[1], {"writes": 0})
            raw = json.dumps(state).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != "/hook":
            return self.end(404)
        self.connection.settimeout(3)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                return self.end(413)
            raw = self.rfile.read(size)
            stamp = self.headers.get("X-MockPier-Time", "")
            data = stamp.encode("ascii") + b"." + raw
            expected = "sha256=" + hmac.new(self.server.key, data, hashlib.sha256).hexdigest()
            if (not hmac.compare_digest(expected, self.headers.get("X-MockPier-Signature", ""))
                    or abs(time.time() - int(stamp)) > 300):
                return self.end(401)
            ev = json.loads(raw)
            event_id, key, version, state = (ev[k] for k in ("event_id", "id", "version", "state"))
            if (ev["service"] != "pay" or type(version) is not int or
                    not all(isinstance(s, str) and s for s in (key, state, event_id))):
                return self.end(422)
        except (KeyError, TypeError, ValueError):
            return self.end(400)
        with self.server.lock:
            server = self.server
            server.attempts += 1
            if server.fail_first and server.attempts == 1:
                return self.end(503)
            old = server.ledger.get(key, {"version": 0, "writes": 0})
            if event_id in server.handled or version <= old["version"]:
                server.ignored += 1
            else:
                server.ledger[key] = {"version": version, "status": state, "writes": old["writes"] + 1}
            server.handled.add(event_id)
            if server.verbose:
                print(f"{key}  {server.ledger[key]}  ignored={server.ignored}", flush=True)
        self.end(204)


class Receiver(http.server.ThreadingHTTPServer):
    def __init__(self, secret, port=0, fail_first=False, verbose=False):
        if len(secret) < 16:
            raise ValueError("Use a disposable MOCKPIER_TEST_SECRET of 16+ characters")
        self.key = secret.encode()
        self.lock = threading.Lock()
        self.ledger = {}
        self.handled = set()
        self.attempts = self.ignored = 0
        self.fail_first, self.verbose = fail_first, verbose
        super().__init__(("127.0.0.1", port), Merchant)


if __name__ == "__main__":
    with Receiver(os.getenv("MOCKPIER_TEST_SECRET", ""), 9000, "--fail-first" in sys.argv, True) as server:
        print("Example merchant listening at http://127.0.0.1:9000/hook", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
