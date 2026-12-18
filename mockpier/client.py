"""Python SDK. Use one room per test run, shared by your client and its controller."""
import http.client
from .contract import pack, unpack, ident, require, Problem


class Client:
    def __init__(self, room="demo", service="pay", port=7319):
        self.room = ident(room)
        self.service = ident(service)
        self.port = port
        self.prefix = "/s/" + room + "/" + service

    @property
    def base_url(self):
        return "http://127.0.0.1:" + str(self.port) + self.prefix

    def _request(self, method, path, body=None, key=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        headers = {"Content-Type": "application/json", "X-MockPier": "local"}
        if key:
            headers["Idempotency-Key"] = key
        try:
            conn.request(method, path, None if body is None else pack(body), headers)
            res = conn.getresponse()
            data = res.read()
            return res.status, unpack(data) if data else None
        finally:
            conn.close()

    def api(self, method, path, body=None, key=None):
        require(path.startswith("/") and not path.startswith("//"), "Use a relative API path")
        return self._request(method, self.prefix + path, body, key)

    def command(self, op, **params):
        code, data = self._request("POST", "/api/" + self.room + "/" + ident(op),
                                   {"service": self.service, **params})
        if code >= 400:
            raise Problem(data["error"], code)
        return data

    def snapshot(self):
        status, result = self._request("GET", "/api/" + self.room)
        if status >= 400:
            raise Problem(result["error"], status)
        return result

    def service_data(self):
        return self.snapshot()["services"][self.service]

    def transition(self, record_id, state, *, delay=0, copies=1):
        return self.command("transition", id=record_id, state=state, delay=delay, copies=copies)

    def advance(self, seconds):
        return self.command("advance", seconds=seconds)

    def seed(self, state, count=1, **fields):
        return self.command("seed", groups=[{"state": state, "count": count, "set": fields}])["records"]
