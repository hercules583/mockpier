"""An embedded, single-process store. Each operation commits one room or nothing."""
import sqlite3
import threading
import logging
import time
import re
import uuid
import hashlib

from . import engine
from .contract import ident, number, pack, unpack, require, Problem


class Store:
    def __init__(self, templates, path=":memory:", sink=None):
        self.templates = templates
        self.sink = sink
        self.lock = threading.RLock()
        self.persistent = path != ":memory:"
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS rooms (name TEXT PRIMARY KEY, doc BLOB, due REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS leases (name TEXT PRIMARY KEY, expires REAL NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.expire()
        # Do not reroute persisted callbacks after restarting with different flags.
        destination = [sink.port, sink.path, sink.room] if sink else []
        fingerprint = hashlib.sha256(pack(destination)).hexdigest()
        previous = self.db.execute("SELECT value FROM settings WHERE key='destination'").fetchone()
        if previous and previous[0] != fingerprint and self.db.execute(
                "SELECT 1 FROM rooms WHERE due IS NOT NULL LIMIT 1").fetchone():
            self.db.close()
            raise Problem("Pending jobs exist. Restart with the previous callback settings or use another database")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('destination', ?)", (fingerprint,))
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._work, daemon=True)

    def start(self):
        self.worker.start()

    def close(self):
        self.stop.set()
        if self.worker.is_alive():
            self.worker.join()
        self.db.close()

    def expire(self):
        with self.lock, self.db:
            now = time.time()
            if self.db.execute("SELECT 1 FROM leases WHERE expires <= ? LIMIT 1", (now,)).fetchone():
                self.db.execute("DELETE FROM rooms WHERE name IN (SELECT name FROM leases WHERE expires <= ?)", (now,))
                self.db.execute("DELETE FROM leases WHERE expires <= ?", (now,))

    def ready(self):
        try:
            with self.lock:
                self.db.execute("SELECT 1 FROM rooms LIMIT 1").fetchone()
            return self.worker.is_alive() and not self.stop.is_set()
        except sqlite3.Error:
            return False

    def fork(self, source, service, ttl):
        number(ttl, 1, 86400)
        self.expire()
        name = "mp-run-" + uuid.uuid4().hex
        with self.lock:
            spec = self.snapshot(source)["services"]
            require(service in spec, "Unknown source service", 404)
            require(name != getattr(self.sink, "room", None), "Reserved room name", 409)
            with self.db:
                require(self.db.execute("SELECT count(*) FROM rooms").fetchone()[0] < 150,
                        "Room limit reached. Remove unused rooms", 409)
                doc = engine.new_room({k: s["spec"] for k, s in spec.items()})
                expiry = time.time() + ttl
                self.db.execute("INSERT INTO rooms VALUES (?, ?, NULL)", (name, pack(doc)))
                self.db.execute("INSERT INTO leases VALUES (?, ?)", (name, expiry))
                return {"room": name, "expires": expiry}

    def external(self, room):
        return bool(self.sink and room == self.sink.room)

    def rooms(self):
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT name FROM rooms ORDER BY name")]

    def transact(self, name, fn, *, tick=True):
        ident(name, "room")
        with self.lock, self.db:
            row = self.db.execute("SELECT doc FROM rooms WHERE name=?", (name,)).fetchone()
            if re.fullmatch(r"mp-run-[a-f0-9]{32}", name):
                lease = self.db.execute("SELECT expires FROM leases WHERE name=?", (name,)).fetchone()
                require(row and lease and lease[0] > time.time(), "Test room expired or removed", 410)
            if row:
                room = unpack(row[0])
            else:
                require(self.db.execute("SELECT count(*) FROM rooms").fetchone()[0] < 150,
                        "Max 150 rooms. Remove a test room or restart in memory", 409)
                room = engine.new_room(self.templates)
            internal = not self.external(name)

            def update():
                if tick and internal:
                    for _, _, svc in engine.services(room):
                        engine.process(svc, engine.clock(room))

            update()
            result = fn(room)
            update()
            for root in room["services"].values():
                engine.enforce_links(root)
            raw = pack(room)
            require(len(raw) < 12 * 1024 * 1024, "Room exceeds 12 MiB. Use another room", 409)
            if not row or raw != row[0]:
                due = min((j["due"] - room["offset"] for _, _, s in engine.services(room)
                           for j in s["jobs"]), default=None)
                self.db.execute("INSERT OR REPLACE INTO rooms VALUES (?,?,?)", (name, raw, due))
            return result

    def snapshot(self, name):
        doc = self.transact(name, lambda r: r)
        return {**doc, "room": name, "time": engine.clock(doc), "rooms": self.rooms(),
                "external": self.external(name), "persistent": self.persistent}

    def run(self, name, op, args):
        if op == "fork":
            return self.fork(name, ident(args.get("service"), "service"), args.get("ttl", 3600))
        if op == "remove":
            require(args.get("confirm") == name, "Echo room name in confirm")
            with self.lock, self.db:
                self.db.execute("DELETE FROM rooms WHERE name=?", (ident(name),))
                self.db.execute("DELETE FROM leases WHERE name=?", (name,))
            return {"deleted": name}
        return self.transact(name, lambda room: engine.control(room, op, args, self.external(name)))

    def call(self, name, slug, method, route, body, token):
        def operate(room):
            s = engine.route(engine.pick(room, slug), method, route)
            now = engine.clock(room)
            code, result, lag = engine.request(s, method, route, body, now, token)
            record(s, now, code)
            return code, result, lag

        def record(s, now, code):
            s["metrics"]["requests"] += 1
            s["metrics"]["errors"] += int(code >= 400)
            engine.trace(s, now, "request", f"{method} {route}", status=code)

        try:
            return self.transact(name, operate)
        except Problem as error:
            # Preserve the request log, never a partially applied business action.
            if name in self.rooms():
                def log_failure(room):
                    if slug in room["services"]:
                        record(engine.route(room["services"][slug], method, route), engine.clock(room), error.status)
                self.transact(name, log_failure)
            raise

    def _deliver(self, name):
        def claim(room):
            for slug, alias, s in engine.services(room):
                job = engine.process(s, engine.clock(room), external=True)
                if job:
                    return slug, alias, job

        work = self.transact(name, claim, tick=False)
        if not work:
            return
        slug, alias, job = work
        status = self.sink.send(job["event"])  # never hold the database lock across HTTP

        def finish(room):
            s = room["services"].get(slug)
            if s and alias:
                s = s.get("resources", {}).get(alias)
            if s and job in s["jobs"]:
                s["jobs"].remove(job)
                engine.finished(s, job, status, engine.clock(room), external=True)
        with self.lock:
            if name in self.rooms():
                self.transact(name, finish, tick=False)

    def _work(self):
        next_cleanup = 0
        while not self.stop.wait(.12):
            if time.monotonic() >= next_cleanup:
                self.expire()
                next_cleanup = time.monotonic() + 1
            with self.lock:
                todo = self.db.execute("SELECT name FROM rooms WHERE due <= ?", (time.time(),)).fetchall()
            for (name,) in todo:
                if self.stop.is_set():
                    break
                try:
                    if self.external(name):
                        self._deliver(name)
                    else:
                        self.transact(name, lambda r: None)
                except (Problem, sqlite3.Error) as error:
                    logging.warning("Scheduler: %s", error)
