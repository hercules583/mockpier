"""An embedded, single-process store. Each operation commits one room or nothing."""
import sqlite3
import threading
import logging
import time

from . import engine
from .contract import ident, pack, unpack, require, Problem


class Store:
    def __init__(self, templates, path=":memory:", sink=None):
        self.templates = templates
        self.sink = sink
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS rooms (name TEXT PRIMARY KEY, doc BLOB, due REAL)")
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._work, daemon=True)

    def start(self):
        self.worker.start()

    def close(self):
        self.stop.set()
        if self.worker.is_alive():
            self.worker.join()
        self.db.close()

    def external(self, room):
        return bool(self.sink and room == self.sink.room)

    def rooms(self):
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT name FROM rooms ORDER BY name")]

    def transact(self, name, fn, *, tick=True):
        ident(name, "room")
        with self.lock, self.db:
            row = self.db.execute("SELECT doc FROM rooms WHERE name=?", (name,)).fetchone()
            if row:
                room = unpack(row[0])
            else:
                require(self.db.execute("SELECT count(*) FROM rooms").fetchone()[0] < 150,
                        "Max 150 rooms. Remove a test room or restart in memory", 409)
                room = engine.new_room(self.templates)
            internal = not self.external(name)

            def update():
                if tick and internal:
                    for svc in room["services"].values():
                        engine.process(svc, engine.clock(room))

            update()
            result = fn(room)
            update()
            raw = pack(room)
            require(len(raw) < 12 * 1024 * 1024, "Room exceeds 12 MiB. Use another room", 409)
            if not row or raw != row[0]:
                due = min((j["due"] - room["offset"] for s in room["services"].values()
                           for j in s["jobs"]), default=None)
                self.db.execute("INSERT OR REPLACE INTO rooms VALUES (?,?,?)", (name, raw, due))
            return result

    def snapshot(self, name):
        doc = self.transact(name, lambda r: r)
        return {**doc, "room": name, "time": engine.clock(doc), "rooms": self.rooms(),
                "external": self.external(name)}

    def run(self, name, op, args):
        if op == "remove":
            require(args.get("confirm") == name, "Echo room name in confirm")
            with self.lock, self.db:
                self.db.execute("DELETE FROM rooms WHERE name=?", (ident(name),))
            return {"deleted": name}
        return self.transact(name, lambda room: engine.control(room, op, args, self.external(name)))

    def call(self, name, slug, method, route, body, token):
        def operate(room):
            s = engine.pick(room, slug)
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
                        record(room["services"][slug], engine.clock(room), error.status)
                self.transact(name, log_failure)
            raise

    def _deliver(self, name):
        def claim(room):
            for slug, s in room["services"].items():
                job = engine.process(s, engine.clock(room), external=True)
                if job:
                    return slug, job

        work = self.transact(name, claim, tick=False)
        if not work:
            return
        slug, job = work
        status = self.sink.send(job["event"])  # never hold the database lock across HTTP

        def finish(room):
            s = room["services"].get(slug)
            if s and job in s["jobs"]:
                s["jobs"].remove(job)
                engine.finished(s, job, status, engine.clock(room), external=True)
        with self.lock:
            if name in self.rooms():
                self.transact(name, finish, tick=False)

    def _work(self):
        while not self.stop.wait(.12):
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
