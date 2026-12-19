"""Process lifecycle for a persistent local API fixture."""
import http.client
import json
import os
import signal
import threading
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from . import __version__
from .contract import Problem, load_templates, number, require
from .hooks import Sink
from .server import Server
from .store import Store


@contextmanager
def writer(path):
    """One host per local DB. The OS drops the lock even if the host is killed."""
    if path == ":memory:":
        yield
        return
    with open(str(Path(path).resolve()) + ".lock", "a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Problem("Database is locked. Attach to the running MockPier host or choose another data directory") from exc
        yield


def launch(args):
    sink = Sink(args.sink, os.getenv("MOCKPIER_TEST_SECRET"), args.sink_room) if args.sink else None
    if args.cmd == "host":
        folder = Path(args.data).expanduser().resolve()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = str(folder / "state.sqlite")
    else:
        path = args.db
    number(args.port, 0, 65535)
    with writer(path):
        store = Store(load_templates(args.templates), path, sink)
        try:
            http = Server(args.port, store)
        except Exception:
            store.close()
            raise
        with http:
            url = f"http://127.0.0.1:{http.server_port}"
            mode = "temporary" if path == ":memory:" else "persistent"
            print(f"MockPier {__version__}  {url}  |  {mode}  |  Local simulation only", flush=True)
            if args.open:
                threading.Timer(.35, webbrowser.open, args=(url,)).start()
            # shutdown() must run off the serve_forever thread.
            previous = signal.getsignal(signal.SIGTERM)
            signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=http.shutdown, daemon=True).start())
            try:
                http.serve_forever(poll_interval=.15)
            except KeyboardInterrupt:
                pass
            finally:
                signal.signal(signal.SIGTERM, previous)


def wait_ready(port, wait=0):
    number(port, 1, 65535)
    deadline = time.monotonic() + number(wait, 0, 120)
    while True:
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            con.request("GET", "/ready")
            reply = con.getresponse()
            body = json.loads(reply.read(8192))
            if reply.status == 200 and isinstance(body, dict) and body.get("mockpier") and body.get("ready") is True:
                return body
        except (http.client.HTTPException, ValueError, OSError):
            pass
        finally:
            con.close()
        if time.monotonic() >= deadline:
            raise Problem(f"MockPier is not ready on 127.0.0.1:{port}. Check the host and data directory")
        time.sleep(.15)
