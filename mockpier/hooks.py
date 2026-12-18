"""The destination comes from the local command line, never an API request or import."""
import hashlib
import hmac
import http.client
import time
from urllib.parse import urlsplit

from .contract import require, ident, pack


def sign(secret, timestamp, raw):
    mac = hmac.new(secret.encode(), str(timestamp).encode("ascii") + b"." + raw, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def verify(secret, timestamp, body, signature, window=300):
    try:
        return (abs(time.time() - int(timestamp)) <= window and
                hmac.compare_digest(sign(secret, timestamp, body), signature))
    except (TypeError, ValueError, UnicodeError):
        return False


class Sink:
    """Only HTTP on literal IPv4 loopback. No redirects, proxies, DNS or TLS bypass."""
    def __init__(self, target, secret, room="demo"):
        self.room = ident(room, "receiver room")
        u = urlsplit(target)
        require(u.scheme == "http" and u.hostname == "127.0.0.1" and u.port
                and u.username is None and not u.query and not u.fragment and u.path.startswith("/")
                and u.path.isascii() and all(32 < ord(c) < 127 for c in u.path),
                "Use http://127.0.0.1:PORT/path for the test receiver")
        require(isinstance(secret, str) and len(secret) >= 16,
                "Set MOCKPIER_TEST_SECRET to a disposable test value of at least 16 characters")
        self.port, self.path, self.secret = u.port, u.path, secret

    def send(self, event):
        body = pack(event["body"])
        stamp = str(int(time.time()))
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            con.request("POST", self.path, body=body, headers={
                "Content-Type": "application/json",
                "X-MockPier-Event": event["event_id"],
                "X-MockPier-Time": stamp,
                "X-MockPier-Signature": sign(self.secret, stamp, body),
                "User-Agent": "MockPier-Test/1",
            })
            return con.getresponse().status
        except (OSError, http.client.HTTPException):
            return 0
        finally:
            con.close()
