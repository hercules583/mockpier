"""Short-lived loopback servers owned by the calling command."""
import threading
from contextlib import contextmanager

from .server import Server
from .store import Store


@contextmanager
def running(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def sandbox(templates, sink=None):
    store = Store(templates, sink=sink)
    try:
        server = Server(0, store)
    except Exception:
        store.close()
        raise
    with running(server) as port:
        yield port
