"""A separate host must outlive clients, including an MCP stdio subprocess."""
import concurrent.futures
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from mockpier.client import Client
from mockpier.contract import Problem, load_templates
from mockpier.hooks import Sink
from mockpier.host import wait_ready
from mockpier.store import Store
from test_onboarding import CLI, ROOT, invoke, mcp_calls


class HostTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.port = 0
        self.process = None
        self.addCleanup(self.stop)
        self.start()
        self.parent = Client("baseline", port=self.port)

    def start(self):
        self.process = subprocess.Popen([*CLI, "host", "--data", self.folder, "--port", str(self.port)],
                                        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        line = self.process.stdout.readline().decode()
        if not line:
            self.fail(self.process.stderr.read().decode())
        self.port = urlsplit(line.split()[2]).port
        self.assertTrue(wait_ready(self.port, 4)["persistent"])

    def stop(self):
        if self.process is not None:
            self.process.terminate()
            self.process.communicate(timeout=8)
            self.process = None

    def test_fixed_endpoint_and_queue_survive_mcp_exit_and_host_restart(self):
        status = invoke("status", "--wait", "2", "--port", str(self.port), check=True)
        self.assertTrue(json.loads(status.stdout)["persistent"])
        order = {"order_id": "P1", "amount": 80, "currency": "CNY"}
        self.parent.api("POST", "/orders", order, "unique")
        raw = mcp_calls(("transition", {"id": "P1", "state": "paid", "copies": 3, "delay": 1800}))
        invoke("mcp", "--room", self.parent.room, "--port", str(self.port), input=raw, check=True)
        self.assertEqual(len(self.parent.service_data()["jobs"]), 3)
        self.stop()
        self.start()
        self.assertEqual(self.parent.api("GET", "/orders/P1")[1]["status"], "paid")
        self.assertEqual(self.parent.api("POST", "/orders", order, "unique")[0], 201)
        self.parent.advance(1801)
        self.assertEqual(self.parent.service_data()["client"]["P1"]["writes"], 1)
        self.assertEqual(self.parent.service_data()["metrics"]["sent"], 3)

    def test_refuse_two_writers_for_one_store(self):
        attempt = invoke("host", "--data", self.folder, "--port", "0")
        self.assertNotEqual(attempt.returncode, 0)
        self.assertIn(b"locked", attempt.stderr)
        self.assertTrue(wait_ready(self.port)["ready"])

    def test_parallel_ci_runs_copy_only_contracts_and_clean_up(self):
        self.parent.seed("paid", count=3)
        self.parent.command("fault", status=503)
        self.parent.advance(9000)
        def worker(_):
            with self.parent.isolated() as app:
                self.assertEqual(app.snapshot()["offset"], 0)
                body = {"order_id": "same-id", "amount": 80, "currency": "CNY"}
                self.assertEqual(app.api("POST", "/orders", body)[0], 201)
                self.assertEqual(len(app.service_data()["items"]), 1)
                return app.room
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.assertEqual(len(set(pool.map(worker, range(10)))), 10)
        self.assertEqual(len(self.parent.service_data()["items"]), 3)
        self.assertEqual(self.parent.snapshot()["rooms"], [self.parent.room])
        self.assertEqual(self.parent.service_data()["fault"]["status"], 503)

    def test_abandoned_rooms_expire_on_real_time_even_across_restart(self):
        run = self.parent.fork(ttl=2)
        run.advance(100000)
        self.assertFalse(run.snapshot()["external"])
        self.stop()
        time.sleep(2.05)
        self.start()
        with self.assertRaises(Problem) as caught:
            run.snapshot()
        self.assertEqual(caught.exception.status, 410)
        self.assertEqual(self.parent.snapshot()["rooms"], [self.parent.room])

    def test_persisted_jobs_cannot_be_retargeted_by_accident(self):
        path = str(Path(self.folder) / "other.sqlite")
        db = Store(load_templates(), path, Sink("http://127.0.0.1:9100/hook", "sample_key_for_ci"))
        db.call("demo", "pay", "POST", "/orders", db.templates["pay"]["sample"], None)
        db.run("demo", "transition", {"service": "pay", "id": "DEMO-1042", "state": "paid", "delay": 500})
        db.close()
        with self.assertRaises(Problem):
            Store(load_templates(), path)
