"""Black-box smoke tests and portable JSON test journeys with JUnit output."""
import copy
import time
import uuid
import xml.etree.ElementTree as ET

from .client import Client
from .bundle import requests_for
from .contract import Problem, require, METHODS

SAFE_COMMANDS = ("transition", "advance", "resend", "sync", "rule", "seed", "reject", "fault")


def expect(actual, expected):
    require(isinstance(expected, dict) and expected, "Provide assertions with expect")
    for path, value in expected.items():
        data = actual
        for part in path.split("."):
            try:
                data = data[int(part)] if isinstance(data, list) else data[part]
            except (KeyError, IndexError, ValueError, TypeError):
                raise Problem(f"{path}: field missing")
        require(type(value) is type(data) and value == data, f"{path}: expected {value!r}, got {data!r}")


def execute(client, steps):
    require(isinstance(steps, list) and 1 <= len(steps) <= 100, "Provide 1-100 test steps")
    checks = []
    for i, step in enumerate(steps):
        started = time.monotonic()
        label = step.get("name", f"Step {i+1}")
        item = {"name": label, "ok": True}
        try:
            if "request" in step:
                method, path = step["request"]
                require(method in METHODS, "Unsupported HTTP method")
                code, body = client.api(method, path, step.get("body"), step.get("key"))
                item["status"] = code
                expect({"code": code, "body": body}, step.get("expect"))
            elif "op" in step:
                require(step["op"] in SAFE_COMMANDS, "Unsupported test action")
                result = client.command(step["op"], **step.get("args", {}))
                if "expect" in step:
                    expect(result, step["expect"])
            else:
                expect(client.service_data(), step.get("expect"))
        except (Problem, ValueError, TypeError, KeyError, OSError) as exc:
            item.update(ok=False, message=str(exc))
        item["ms"] = round((time.monotonic() - started)*1000, 1)
        checks.append(item)
        if not item["ok"]:
            break
    return {"ok": all(r["ok"] for r in checks), "room": client.room,
            "service": client.service, "checks": checks, "skipped": len(steps)-len(checks)}


def smoke_steps(spec):
    steps = []
    if "create" not in spec:
        for route, (method, path, sample) in zip(spec["routes"][:20], requests_for(spec)):
            steps.append({"name": f"{method} {path}", "request": [method, path],
                          "body": sample if isinstance(sample, dict) else {},
                          "expect": {"code": route.get("status", 200)}})
        return steps
    key = spec["sample"][spec["key"]]
    p = spec["read"].replace("{id}", key)
    create = {"request": ["POST", spec["create"]], "body": spec["sample"], "key": "check",
              "expect": {"code": spec.get("created_status", 201)}}
    steps.extend([
        {"name": "Create", **create}, {"name": "Idempotent replay", **create},
        {"name": "Read", "request": ["GET", p], "expect": {"code": 200}},
        {"name": "Arm one failure", "op": "fault", "args": {"status": 503}},
        {"name": "Outage", "request": ["GET", p], "expect": {"code": 503}},
        {"name": "Recovery", "request": ["GET", p], "expect": {"code": 200}},
    ])
    targets = spec["states"][spec["initial"]]
    if targets:
        steps.extend([
            {"name": "Delay and repeat", "op": "transition",
             "args": {"id": key, "state": targets[0], "copies": 3, "delay": 3600}},
            {"name": "No early webhook", "expect": {"metrics.sent": 0}},
            {"name": "Advance one hour", "op": "advance", "args": {"seconds": 3601}},
            {"name": "Exactly one example client write",
             "expect": {"metrics.sent": 3, "metrics.ignored": 2, f"client.{key}.writes": 1,
                        f"client.{key}.state": targets[0]}},
        ])
    return steps


def check(port, spec, steps=None, keep=False):
    client = Client("check-" + uuid.uuid4().hex[:12], spec["slug"], port)
    snap = client.snapshot()
    require(not snap["external"], "Checks must use an isolated receiver")
    try:
        if spec["slug"] not in snap["services"]:
            client.command("install", spec=spec)
        result = execute(client, smoke_steps(spec) if steps is None else steps)
        result["trail"] = client.service_data()["trail"]
        result["retained"] = keep
        return result
    finally:
        if not keep:
            client.command("remove", confirm=client.room)


def junit(reports):
    suite = ET.Element("testsuite", name="mockpier", tests=str(sum(len(r["checks"]) for r in reports)),
                       failures=str(sum(not r["ok"] for r in reports)))
    for report in reports:
        for c in report["checks"]:
            case = ET.SubElement(suite, "testcase", classname=report["service"], name=c["name"],
                                 time=str(c["ms"]/1000))
            if not c["ok"]:
                ET.SubElement(case, "failure", message=c["message"])
    return ET.tostring(suite, encoding="utf-8", xml_declaration=True)
