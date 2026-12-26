"""Small, data-only API contracts. No expression evaluation, remote references or plugins."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(ok, message, code=400):
    if not ok:
        raise Problem(message, code)


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def unpack(raw):
    try:
        data = json.loads(raw)
        pack(data)  # reject NaN, Infinity and unpaired surrogates
        return data
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Problem("Invalid JSON") from exc


def same_json(left, right):
    """Python treats true, 1 and 1.0 as equal, even inside lists and objects."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_json(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_json(a, b) for a, b in zip(left, right))
    return left == right


def is_run_room(name):
    return bool(re.fullmatch(r"mp-run-[a-f0-9]{32}", name))


def number(value, low=0, high=86400):
    require(type(value) is int and low <= value <= high, f"Expected integer {low}..{high}")
    return value


def ident(value, kind="id"):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value),
            f"Invalid {kind}. Use 1-64 letters, digits, _ or -")
    return value


def valid_path(s):
    return (isinstance(s, str) and len(s) <= 200 and s.startswith("/") and
            all(re.fullmatch(r"[\w.~-]+|\{[\w-]+\}", part) and part not in {".", ".."}
                for part in s[1:].split("/")))


def match(template, path):
    parts = template.split("/")
    values = path.split("/")
    if len(parts) != len(values):
        return None
    params = {}
    for part, value in zip(parts, values):
        if part.startswith("{") and value:
            params[part[1:-1]] = value
        elif part != value:
            return None
    return params


KINDS = {
    "string": lambda v: isinstance(v, str) and v.strip(),
    "integer": lambda v: type(v) is int,
    "positive": lambda v: type(v) is int and v > 0,
    "number": lambda v: type(v) in (float, int),
    "boolean": lambda v: type(v) is bool,
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "any": lambda v: v is not None,
}
METHODS = ("GET", "POST", "PATCH", "PUT", "DELETE")
DEFAULT_RESPONSE = {"id": "{{id}}", "status": "{{state}}", "version": "{{version}}", "data": "{{input}}"}


def check_fields(fields, body):
    require(isinstance(body, dict), "Expected a JSON object", 422)
    for k, kind in fields.items():
        require(KINDS[kind](body.get(k)), f"{k}: expected {kind}", 422)


def check_schema(fields):
    require(isinstance(fields, dict) and all(isinstance(k, str) and isinstance(v, str)
            and v in KINDS for k, v in fields.items()), "Invalid required field types")


def issued_id(spec, payload):
    """Resolve only the declared dotted path. Never guess an ID from another field."""
    for part in spec["server_id"].split("."):
        require(isinstance(payload, dict) and part in payload, "Issued ID missing at " + spec["server_id"])
        payload = payload[part]
    return ident(payload, "issued ID")


def validate(spec):
    require(isinstance(spec, dict) and len(pack(spec)) < 300_000, "Expected a contract under 300 KB")
    spec = copy.deepcopy(spec)
    ident(spec.get("slug"), "service slug")
    for k in ("name", "zh"):
        if k == "name" or k in spec:
            require(isinstance(spec.get(k), str) and 0 < len(spec[k]) <= 120, "Invalid service name")
    routes = spec.setdefault("routes", [])
    actions = spec.setdefault("actions", [])
    require(isinstance(routes, list) and isinstance(actions, list)
            and len(routes) + len(actions) <= 200, "Limit is 200 routes")
    seen = set()

    def register(verb, path):
        require(verb in METHODS and valid_path(path), f"Invalid route {verb} {path}")
        sig = (verb, re.sub(r"\{[^}]+\}", "{}", path))
        require(sig not in seen, f"Duplicate route {verb} {path}")
        seen.add(sig)

    if "create" in spec:
        register("POST", spec["create"])
        register("GET", spec.get("read"))
        require("{" not in spec["create"] and spec["read"].count("{") == 1
                and "{id}" in spec["read"], "Use a literal create path and {id} in read")
        if "server_id" in spec:
            require("key" not in spec and not spec.get("resources") and not spec.get("variants"),
                    "Use one server-issued collection without key, variants or children")
            address = spec["server_id"]
            require(isinstance(address, str) and 0 < len(address) <= 512, "Specify a server_id response path")
            node = spec.get("create_response", spec.get("response", DEFAULT_RESPONSE))
            for part in address.split("."):
                ident(part, "ID field")
                require(isinstance(node, dict) and part in node, "Missing server_id in creation response")
                node = node[part]
            require(node == "{{id}}", "server_id must point to {{id}}")
            require(spec.get("created_status") not in (204, 205), "A generated ID needs a response body")
        else:
            require("create_response" not in spec, "create_response requires server_id")
            key = ident(spec.get("key"), "key")
        states = spec.get("states")
        require(isinstance(states, dict) and 1 <= len(states) <= 48, "Expected 1-48 states")
        for state, targets in states.items():
            ident(state, "state")
            require(isinstance(targets, list) and all(isinstance(s, str) and s in states
                    for s in targets), f"Unknown destination in {state}")
        require(ident(spec.get("initial"), "initial") in states, "Unknown initial state")
        check_schema(spec.setdefault("required", {}))
        sample = spec.get("sample")
        check_fields(spec["required"], sample)
        if "server_id" in spec:
            require(address.split(".")[-1] not in sample, "Do not send a server-issued ID")
        else:
            ident(sample.get(key), key)
        require(len(pack(sample)) <= 16384, "Sample exceeds 16 KiB")
        variants = spec.get("variants", {})
        require(isinstance(variants, dict) and set(variants) <= set(states), "Invalid variants")
        for a in actions:
            require(isinstance(a, dict), "Invalid action")
            register(a.get("method"), a.get("path"))
            require(a["method"] != "GET" and "{id}" in a["path"]
                    and ident(a.get("to"), "destination") in states, "Invalid action target")
        number(spec.get("created_status", 201), 200, 299)
    else:
        require(routes and not actions, "Define at least one route or a create/read pair")
    for r in routes:
        require(isinstance(r, dict), "Invalid route")
        register(r.get("method"), r.get("path"))
        number(r.get("status", 200), 200, 599)
        check_schema(r.get("required", {}))
    extras = spec.get("resources", {})
    require(isinstance(extras, dict) and len(extras) <= 12, "Up to 12 additional resources")
    for alias, child in extras.items():
        ident(alias, "resource")
        require("create" in spec and isinstance(child, dict) and "create" in child
                and "server_id" not in child and not child.get("resources") and not child.get("routes") and not child.get("links"),
                "Additional resources must be flat create/read pairs, with optional actions")
        require(child.get("slug") == alias and alias != spec["slug"], "Use a distinct slug matching the resource")
        child = extras[alias] = validate(child)
        register("POST", child["create"])
        register("GET", child["read"])
        for action in child["actions"]:
            register(action["method"], action["path"])
    links = spec.get("links", {})
    require(isinstance(links, dict) and set(links) <= set(extras), "Link to an existing resource")
    for alias, rule in links.items():
        child = extras[alias]
        require(isinstance(rule, dict) and set(rule) <= {"field", "states", "amount", "limit", "exclude"},
                "Unsupported link property")
        field = ident(rule.get("field"), "parent ID field")
        require(field != child["key"] and field in child["sample"], "Specify the parent ID in the child sample")
        for key, target in (("states", spec), ("exclude", child)):
            values = rule.get(key, [])
            require(isinstance(values, list) and all(isinstance(v, str) and v in target["states"] for v in values),
                    "Unknown link state")
        if "amount" in rule or "limit" in rule:
            for k, target in (("amount", child), ("limit", spec)):
                value = target["sample"].get(ident(rule.get(k), k))
                require(type(value) is int and value > 0, "Use positive integer samples for linked amounts")
    routes.sort(key=lambda r: r["path"].count("{"))
    return spec


def render(template, ctx):
    """Only full JSON string values are substituted. Unknown paths become null."""
    if isinstance(template, dict):
        return {k: render(v, ctx) for k, v in template.items()}
    if isinstance(template, list):
        return [render(v, ctx) for v in template]
    if isinstance(template, str) and re.fullmatch(r"\{\{[\w.-]+\}\}", template):
        for key in template[2:-2].split("."):
            ctx = ctx.get(key) if isinstance(ctx, dict) else None
        return ctx
    return template


def response(spec, obj):
    pattern = spec.get("variants", {}).get(obj["state"], spec.get("response", DEFAULT_RESPONSE))
    return render(pattern, obj)


def load_templates(folder=None):
    base = Path(folder) if folder else Path(__file__).with_name("templates")
    specs = [validate(unpack(p.read_bytes())) for p in sorted(base.glob("*.json"))]
    require(specs and len({s["slug"] for s in specs}) == len(specs), "Missing or duplicate templates")
    specs.sort(key=lambda s: s["slug"] != "pay")
    return {s["slug"]: s for s in specs}
