"""Draft a stateful collection from one sanitized POST exchange, without replaying it."""
import re

from .contract import check_fields, check_schema, ident, number, require, same_json, valid_path, validate


def _kind(value):
    kind = {str: "string", bool: "boolean", int: "integer", float: "number"}.get(type(value))
    require(kind, "Use a flat request with non-null scalar fields or write a flow")
    return kind


def _example(fields, key, index):
    body = {}
    for i, (name, kind) in enumerate(fields.items()):
        n = i * 2 + index
        body[name] = {"string": f"test-{n}", "integer": n, "number": n + .5, "boolean": (i + index) % 2 == 1}[kind]
    if key is not None:
        body[key] = f"TEST-{index}"
    return body


def _probe(spec, fields, bindings):
    """Mechanical mapping check only. Never substitute this for a user's tests."""
    creates, reads = [], []
    for i in (1, 2):
        body = _example(fields, spec["key"], i)
        read = spec["read"].replace("{id}", body[spec["key"]])
        expected = {"body." + name: body[field] for name, field in bindings.items()}
        creates.append({"name": f"Write {i}", "request": ["POST", spec["create"]], "body": body,
                        "expect": {"code": spec["created_status"], **expected}})
        reads.append({"name": f"Read {i}", "request": ["GET", read], "expect": {"code": 200, **expected}})
    return {"name": "Synthetic field mapping", "steps": creates + reads}


def from_exchange(pair, slug, flows):
    """Bind exact name/type/value matches. Never pick one of several possible IDs."""
    request, reply = pair.get("request"), pair.get("response")
    require(isinstance(request, dict) and isinstance(reply, dict)
            and set(request) <= {"method", "path", "body", "headers"}
            and set(reply) <= {"status", "body", "headers"},
            "Provide request {method, path, body} and response {status, body}")
    path, body, result = request.get("path"), request.get("body"), reply.get("body")
    require(request.get("method") == "POST" and valid_path(path) and "{" not in path and path.isascii(),
            "Samples need one POST with a literal relative path, without host or query")
    status = number(reply.get("status"), 200, 299)
    require(status not in (204, 205) and isinstance(body, dict) and body and isinstance(result, dict) and result,
            "Use a successful JSON object request and response")
    require(isinstance(flows, dict) and set(flows) <= {path}, f"Supply rules only for POST {path}")
    rule = flows.get(path, {})
    require(isinstance(rule, dict) and set(rule) <= {"key", "read", "initial", "required", "states", "actions", "webhook"},
            "Sample rules allow key, read, initial, required, states, actions and webhook")
    fields = {ident(k, "sample field"): _kind(v) for k, v in body.items()}
    require(len(fields) <= 100, "Use up to 100 sample fields")
    warnings = []
    if request.get("headers") or reply.get("headers"):
        warnings.append("Headers ignored. Remove headers and confirm any signing or authentication separately")
    candidates = [k for k, kind in fields.items()
                  if kind == "string" and (k.lower() == "id" or k.endswith(("_id", "-id", "Id", "ID")))]
    if "key" in rule:
        key = ident(rule["key"], "key")
        require(fields.get(key) == "string", "The key must be a string field in the sample request")
        ident(body[key], "sample ID")
    elif len(candidates) == 1:
        key = candidates[0]
        warnings.append(f"Confirm key {key} in flows[{path}]")
    else:
        key = "mockpier_id"
        require(key not in fields, "Supply key explicitly to resolve ambiguous IDs")
        warnings.append(f"Using synthetic mockpier_id. Specify key in flows[{path}]. Candidates: {', '.join(candidates) or 'none'}")
    read = rule.get("read", path + "/{id}")
    if "read" not in rule:
        warnings.append(f"Confirm the lookup path GET {read}")
    required = rule.get("required", fields)
    check_schema(required)
    require(set(required) <= set(fields), "Required fields must be present in the request sample")
    if "required" in rule:
        check_fields(required, body)
    else:
        warnings.append("Confirm required field names and types. A successful request cannot establish optionality")

    bindings, states, unmatched = {}, {}, []

    def map_response(node, prefix=""):
        require(len(prefix) < 512, "Use short response field paths")
        mapped = {}
        for name, value in node.items():
            ident(name, "response field")
            address = prefix + name
            if isinstance(value, dict) and value:
                mapped[name] = map_response(value, address + ".")
            elif name in body and same_json(body[name], value):
                bindings[address] = name
                mapped[name] = "{{id}}" if name == key else "{{input." + name + "}}"
            elif name not in body and name in ("status", "state") and isinstance(value, str) and re.fullmatch(
                    r"[A-Za-z][A-Za-z0-9_-]{0,31}", value):
                states[address] = value
                mapped[name] = "{{state}}"
            elif name not in body and name in ("code", "ok", "success") and type(value) in (int, bool):
                mapped[name] = value
            else:
                mapped[name] = None
                unmatched.append(address)
        return mapped

    pattern = map_response(result)
    require(len(states) <= 1, "Multiple response states need an explicit flow with a response mapping")
    initial = next(iter(states.values()), rule.get("initial", "created"))
    if "initial" in rule:
        require(rule["initial"] == initial, "The initial state conflicts with the response sample")
    elif states:
        warnings.append(f"Confirm initial state at {next(iter(states))}")
    if unmatched:
        warnings.append("Unmapped response fields left null: " + ", ".join(unmatched))
    if not bindings:
        warnings.append("No request fields echoed. Define the response mapping in a full design brief")
    spec = validate({"slug": slug, "name": slug, "create": path, "read": read, "key": key,
                     "created_status": status, "initial": initial, "states": {initial: []},
                     "required": required, "sample": _example(fields, key, 1), "response": pattern, **rule})
    return {"spec": spec, "warnings": warnings, "probe": _probe(spec, fields, bindings),
            "sample": {"bindings": bindings, "state_fields": list(states), "unmapped": unmatched,
                       "headers_ignored": "headers" in request or "headers" in reply}}
