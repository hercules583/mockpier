"""Black-box smoke tests and portable JSON test journeys with JUnit output."""
import re
import time
import uuid
import xml.etree.ElementTree as ET

from .client import Client
from .bundle import requests_for
from .contract import DEFAULT_RESPONSE, METHODS, Problem, ident, issued_id, match, require, same_json, valid_path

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
        require(same_json(value, data), f"{path}: expected {value!r}, got {data!r}")


def route_kind(spec, method, path):
    """A misspelled route and a missing record both return 404 over HTTP."""
    require(valid_path(path) and "{" not in path, "Use a concrete, relative contract path")
    if any(r["method"] == method and r["path"] == path for r in spec["routes"]):
        return "static", None
    for resource in [spec, *spec.get("resources", {}).values()]:
        if method == "POST" and path == resource.get("create"):
            return "create", resource
        if method == "GET" and "read" in resource and match(resource["read"], path) is not None:
            return "read", resource
        if any(a["method"] == method and match(a["path"], path) is not None for a in resource["actions"]):
            return "action", resource
    if any(r["method"] == method and match(r["path"], path) is not None for r in spec["routes"]):
        return "static", None
    raise Problem(f"Undeclared route {method} {path}. Check the method and path before asserting its status")


def has_value(value):
    if isinstance(value, dict):
        return any(has_value(v) for v in value.values())
    if isinstance(value, list):
        return any(has_value(v) for v in value)
    return value is not None


def observed_field(resource, expected, kind):
    """Literal labels, HTTP codes and null placeholders are not business observations."""
    def dynamic_path(node, parts, value):
        if isinstance(node, str) and re.fullmatch(r"\{\{(?:state|version|id|input(?:\.[\w.-]+)?)\}\}", node):
            return has_value(value) and not (resource.get("server_id") and node == "{{id}}")
        if parts:
            key, *tail = parts
            if isinstance(node, dict) and key in node:
                return dynamic_path(node[key], tail, value)
            if isinstance(node, list) and key.isdecimal() and int(key) < len(node):
                return dynamic_path(node[int(key)], tail, value)
            return False
        # An asserted envelope may contain a literal label and only null substitutions.
        if isinstance(node, dict) and isinstance(value, dict):
            return any(dynamic_path(node.get(k), [], v) for k, v in value.items())
        if isinstance(node, list) and isinstance(value, list):
            return any(dynamic_path(t, [], v) for t, v in zip(node, value))
        return False

    templates = [resource.get("response", DEFAULT_RESPONSE), *resource.get("variants", {}).values()]
    if kind == "create" and "create_response" in resource:
        templates = [resource["create_response"]]
    return any(value is not None and (k == "body" or k.startswith("body."))
               and all(dynamic_path(t, k.split(".")[1:], value) for t in templates)
               for k, value in expected.items())


def resolve_step(step, saved):
    """Substitute only identifiers from successful creates within this one case."""
    allowed = {"name", "expect"}
    if "request" in step:
        allowed.update({"request", "body", "key", "capture"})
    elif "op" in step:
        allowed.update({"op", "args"})
    require(set(step) <= allowed, "Unknown test setting: " + ", ".join(sorted(set(step) - allowed)))

    def substitute(text):
        def get(match):
            name = match.group(1)
            require(name in saved, f"Unknown capture {name}")
            return saved[name]

        result = re.sub(r"\$\{([\w-]+)\}", get, text)
        require("${" not in result, "Invalid capture reference")
        return result

    def expected(obj):
        if isinstance(obj, dict):
            values = {substitute(k): expected(v) for k, v in obj.items()}
            require(len(values) == len(obj), "Duplicate assertion after resolving captured IDs")
            return values
        if isinstance(obj, list):
            return [expected(v) for v in obj]
        return substitute(obj) if isinstance(obj, str) else obj

    result = dict(step)
    if "request" in step:
        method, path = step["request"]
        result["request"] = [method, substitute(path)]
    if "expect" in step:
        result["expect"] = expected(step["expect"])
    if "op" in step and "id" in step.get("args", {}):
        result["args"] = dict(step["args"], id=substitute(step["args"]["id"]))
    return result


def execute(client, steps, spec=None, started_at=None):
    require(isinstance(steps, list) and 1 <= len(steps) <= 100, "Provide 1-100 test steps")
    if spec is None:
        spec = client.service_data()["spec"]
    checks = []
    saved = {}
    seen_dynamic = False
    for i, step in enumerate(steps):
        started = time.monotonic()
        require(isinstance(step, dict), "Each step must be an object")
        label = step.get("name", f"Step {i+1}")
        require(isinstance(label, str), "Step name must be text")
        item = {"name": label, "ok": True}
        observed = False
        try:
            step = resolve_step(step, saved)
            if "request" in step:
                require("op" not in step, "Use either request or op in each step")
                method, path = step["request"]
                require(method in METHODS, "Unsupported HTTP method")
                kind, resource = route_kind(spec, method, path)
                item.update(route=kind, method=method, path=path)
                if "capture" in step:
                    name = ident(step["capture"], "capture name")
                    require(kind == "create" and resource.get("server_id"), "Capture needs a server-issued create")
                    require(name not in saved, f"Duplicate capture {name}")
                code, body = client.api(method, path, step.get("body"), step.get("key"))
                item["status"] = code
                expect({"code": code, "body": body}, step.get("expect"))
                if "capture" in step:
                    require(200 <= code < 300, "Cannot capture a failed creation")
                    saved[name] = issued_id(resource, body)
                if kind != "static" and 200 <= code < 300:
                    seen_dynamic = True
                    observed = observed_field(resource, step["expect"], kind)
                    if kind == "read" and observed and saved:
                        item["readback"] = match(resource["read"], path)["id"] in saved.values()
            elif "op" in step:
                require(step["op"] in SAFE_COMMANDS, "Unsupported test action")
                result = client.command(step["op"], **step.get("args", {}))
                if "expect" in step:
                    expect(result, step["expect"])
            else:
                expect(client.service_data(), step.get("expect"))
                observed = seen_dynamic and any(
                    re.match(r"^(?:resources\.[^.]+\.)?(?:items|client)\.[^.]+\.", k) and has_value(v)
                    for k, v in step["expect"].items())
            if observed and started_at is not None:
                item["observation_ms"] = round((time.monotonic() - started_at) * 1000, 2)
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
    key = "${created}" if "server_id" in spec else spec["sample"][spec["key"]]
    p = spec["read"].replace("{id}", key)
    create = {"request": ["POST", spec["create"]], "body": spec["sample"], "key": "check",
              "expect": {"code": spec.get("created_status", 201)}}
    first, replay = dict(create), dict(create)
    if "server_id" in spec:
        first["capture"] = "created"
        replay["expect"] = {**create["expect"], "body." + spec["server_id"]: key}
    steps.extend([
        {"name": "Create", **first}, {"name": "Idempotent replay", **replay},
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
    for alias, resource in [(None, spec), *spec.get("resources", {}).items()]:
        sample = dict(resource["sample"])
        rid = sample[resource["key"]] if alias else key
        prefix = resource["create"]
        if alias:
            link = spec.get("links", {}).get(alias)
            if link:
                sample[link["field"]] = key
            lookup = resource["read"].replace("{id}", rid)
            initial = resource["initial"]
            steps.extend([
                {"name": f"Create {prefix}", "request": ["POST", prefix], "body": sample,
                 "expect": {"code": resource.get("created_status", 201)}},
                {"name": f"Read back {prefix}", "request": ["GET", lookup],
                 "expect": {"code": 200}},
                {"name": f"Stored {prefix} input",
                 "expect": {f"resources.{alias}.items.{rid}.input": sample}},
            ])
            dest = resource["states"][initial]
            if dest:
                steps.append({"name": f"Transition {prefix}", "op": "transition",
                              "args": {"resource": alias, "id": rid, "state": dest[0]}})
                steps.append({"name": f"Check {prefix} state",
                              "expect": {f"resources.{alias}.items.{rid}.state": dest[0]}})
        missing = "missing" if rid != "missing" else "absent"
        steps.append({"name": f"Unknown ID on {prefix}",
                      "request": ["GET", resource["read"].replace("{id}", missing)], "expect": {"code": 404}})
    return steps


def check(port, spec, steps=None, keep=False, *, started_at=None):
    client = Client("check-" + uuid.uuid4().hex[:12], spec["slug"], port)
    snap = client.snapshot()
    require(not snap["external"], "Checks must use an isolated receiver")
    try:
        if spec["slug"] not in snap["services"]:
            client.command("install", spec=spec)
        else:
            require(same_json(snap["services"][spec["slug"]]["spec"], spec),
                    "Saved contract differs from startup template. Use check --spec with the saved contract.")
        result = execute(client, smoke_steps(spec) if steps is None else steps, spec,
                         started_at if steps is not None else None)
        result.update(scope="sandbox", application_tested=False, kind="smoke" if steps is None else "case",
                      static_routes=[r["method"] + " " + r["path"] for r in spec["routes"]])
        result["trail"] = client.service_data()["trail"]
        result["retained"] = keep
        return result
    finally:
        if not keep:
            client.command("remove", confirm=client.room)


def junit(reports):
    suite = ET.Element("testsuite", name="mockpier.sandbox", tests=str(sum(len(r["checks"]) for r in reports)),
                       failures=str(sum(not r["ok"] for r in reports)))
    for report in reports:
        for c in report["checks"]:
            case = ET.SubElement(suite, "testcase", classname=report["service"], name=c["name"],
                                 time=str(c["ms"]/1000))
            if not c["ok"]:
                ET.SubElement(case, "failure", message=c["message"])
    return ET.tostring(suite, encoding="utf-8", xml_declaration=True)


def regression_case(service, key):
    """Derive a minimal regression from state changes, not an HTTP traffic dump."""
    resource = service["items"].get(key)
    require(resource, "Unknown record", 404)
    changes = resource.get("changes")
    require(changes, "Choose an API-created record with 1-32 state changes")
    spec = service["spec"]
    synthetic = spec["sample"]
    ref = "${replay}" if "server_id" in spec else synthetic[spec["key"]]
    steps = [{"name": "Create synthetic record", "request": ["POST", spec["create"]],
              "body": synthetic, "expect": {"code": spec.get("created_status", 201)}}]
    if "server_id" in spec:
        steps[0]["capture"] = "replay"
    delivered = None
    count = delay = 0
    for version, change in enumerate(changes, 2):
        steps.append({"name": f"v{version} · {change['state']}", "op": "transition",
                      "args": {"id": ref, **change}})
        if change["copies"]:
            delivered = {"state": change["state"], "version": version}
            count += change["copies"]
            delay = max(delay, change["delay"])
    if delay:
        steps.append({"name": "Release delayed notifications", "op": "advance",
                      "args": {"seconds": delay + 1}})
    expected = {f"items.{ref}.state": changes[-1]["state"], "metrics.sent": count}
    if delivered:
        expected.update({f"client.{ref}.{k}": v for k, v in delivered.items()})
        if sum(bool(step["copies"]) for step in changes) == 1:
            expected[f"client.{ref}.writes"] = 1
            expected["metrics.ignored"] = count - 1
    else:
        expected["client"] = {}
    steps.append({"name": "Verify provider and example client", "expect": expected})
    return {"service": spec["slug"], "steps": steps}
