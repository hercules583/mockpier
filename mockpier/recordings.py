"""Read a redacted creation and lookup pair offline. Never execute recorded scripts."""
import re
from urllib.parse import urlsplit

from .contract import check_fields, check_schema, ident, number, require, same_json, unpack, valid_path, validate
from .samples import _example, _kind


# Common transport metadata has no bearing on the simulated API.
IGNORED_HEADERS = {"accept", "content-type", "content-length", "user-agent", "host", "connection",
                   "accept-encoding", "accept-language", "cache-control", "date", "server",
                   "sec-fetch-mode", "sec-fetch-site", "sec-fetch-dest"}


def is_recording(data):
    return isinstance(data, dict) and ("log" in data or "lookup" in data or ("info" in data and "item" in data))


def _json(text):
    require(isinstance(text, str), "Include the recorded JSON as text")
    value = unpack(text)
    require(isinstance(value, dict) and value, "Use non-empty JSON objects in the recording")
    return value


def _entry(entry, kind):
    """Select request/response fields only. No hosts or captured metadata in the result."""
    if kind == "postman":
        examples = entry.get("response", [])
        require(isinstance(examples, list) and len(examples) == 1, "Save exactly one response per Postman item")
        reply = examples[0]
        require(isinstance(reply, dict), "Expected a saved Postman response object")
        req = reply.get("originalRequest") or entry.get("request")
        require(isinstance(req, dict), "Save a Postman request with the response")
        url = req.get("url")
        if isinstance(url, dict):
            require(not url.get("query"), "Remove query parameters")
            url = url.get("raw")
        content = req.get("body") or {}
        require(isinstance(content, dict) and content.get("mode", "raw") == "raw", "Use a raw Postman body")
        request_body = content.get("raw")
        code, payload = reply.get("code"), _json(reply.get("body"))
    else:
        req, reply = entry.get("request"), entry.get("response")
        require(isinstance(req, dict) and isinstance(reply, dict), "Supply a request and response per entry")
        code = reply.get("status")
        if kind == "har":
            url = req.get("url")
            content = reply.get("content", {})
            post = req.get("postData") or {}
            require(isinstance(content, dict) and not content.get("encoding") and isinstance(post, dict),
                    "Use decoded HAR response and request text")
            request_body = post.get("text")
            payload = _json(content.get("text"))
        else:
            url = req.get("path")
            request_body, payload = req.get("body"), reply.get("body")
            require(isinstance(payload, dict) and payload, "Expected a JSON response object")

    for part in (req, reply):
        headers = part.get("headers") or part.get("header") or []
        require(isinstance(headers, dict) or isinstance(headers, list) and all(isinstance(h, dict) for h in headers),
                "Invalid header list")
        names = headers.keys() if isinstance(headers, dict) else (h.get("name", h.get("key", "")) for h in headers)
        require(not part.get("auth") and not part.get("cookies") and not part.get("queryString")
                and all(str(n).lower() in IGNORED_HEADERS for n in names),
                "Use redacted samples. Remove credentials, cookies, query data and other headers")
    require(isinstance(url, str) and url.isascii() and not re.search(r"[\s?#\\]", url),
            "Use a literal URL without queries, fragments or whitespace")
    parsed = urlsplit(url)
    origin = (parsed.scheme, parsed.netloc.lower())
    if kind == "pair":
        require(not any(origin) and url.startswith("/") and not url.startswith("//"), "Use relative sample paths")
    else:
        require(parsed.scheme in ("http", "https") and parsed.hostname and "@" not in parsed.netloc
                and "{" not in parsed.netloc, "Use concrete HTTP URLs without credentials")
    require(valid_path(parsed.path) and "{" not in parsed.path, "Use a concrete path in the recording")
    method = req.get("method")
    if method == "POST":
        body = request_body if kind == "pair" else _json(request_body)
        require(isinstance(body, dict) and 1 <= len(body) <= 100, "Use 1-100 scalar POST fields")
    else:
        require(method == "GET" and not request_body, "Use a POST and a bodyless GET")
        body = None
    return origin, parsed.path, body, number(code, 200, 299), payload


def _entries(data, selection):
    if "log" in data:
        require(isinstance(data["log"], dict), "Expected a HAR log object")
        kind, entries = "har", data["log"].get("entries")
    elif "lookup" in data:
        require(selection is None, "Entry numbers apply only to HAR and Postman files")
        kind, entries = "pair", [data, data["lookup"]]
    else:
        require(not data.get("auth"), "Remove Postman auth before import")
        kind, entries = "postman", data["item"]
    require(isinstance(entries, list) and 2 <= len(entries) <= 5000, "Use a list with 2-5000 entries")
    if selection is None:
        require(len(entries) == 2, 'Select the POST and GET by number in --brief, e.g. "entries": [2, 4]')
        selection = [1, 2]
    require(isinstance(selection, list) and len(selection) == 2
            and all(type(i) is int and 1 <= i <= len(entries) for i in selection) and selection[0] != selection[1],
            "Supply two distinct entry numbers starting at 1, POST then GET")
    chosen = [entries[i - 1] for i in selection]
    require(all(isinstance(e, dict) for e in chosen), "Expected two request and response objects")
    skipped = [i for i in range(1, len(entries) + 1) if i not in selection]
    first, second = (_entry(e, kind) for e in chosen)
    require(first[0] == second[0] and first[2] and second[2] is None and second[3] == 200
            and first[3] not in (204, 205), "Use one origin, a successful POST, then a GET with status 200")
    return kind, first, second, selection, skipped


def _leaves(node, prefix=""):
    require(len(prefix) <= 512, "Use short response paths")
    for name, value in node.items():
        path = prefix + ident(name, "response field")
        if isinstance(value, dict) and value:
            yield from _leaves(value, path + ".")
        else:
            yield path, value


def _probe(spec, fields, bindings):
    writes, reads = [], []
    for i in (1, 2):
        body = _example(fields, None, i)
        label = f"row{i}"
        ref = "${" + label + "}"
        writes.append({"name": f"Issue {i}", "request": ["POST", spec["create"]], "body": body,
                       "capture": label, "expect": {"code": spec["created_status"]}})
        expected = {"body." + path[5:]: body[k] for path, k in bindings.items() if path.startswith("read.")}
        reads.append({"name": f"Lookup {i}", "request": ["GET", spec["read"].replace("{id}", ref)],
                      "expect": {"code": 200, **expected}})
    return {"name": "Synthetic ID and mapping probe", "steps": writes + reads}


def from_recording(data, slug, flows, selection=None):
    """Infer only a response-issued ID that also occurs in the observed GET path."""
    kind, first, second, selected, skipped = _entries(data, selection)
    _, create, body, status, created = first
    _, lookup, _, _, result = second
    require(isinstance(flows, dict) and set(flows) <= {create}, f"Supply rules only for POST {create}")
    rule = flows.get(create, {})
    allowed = {"required", "initial", "states", "actions", "webhook", "aliases", "read", "server_id"}
    require(isinstance(rule, dict) and set(rule) <= allowed, "Unknown rule for a recorded flow")
    fields = {ident(k, "sample field"): _kind(v) for k, v in body.items()}
    issued = ident(lookup.rsplit("/", 1)[-1], "final lookup segment")
    candidates = [path for path, value in _leaves(created) if value == issued]
    require(len(candidates) == 1 and issued not in body.values() and lookup.split("/").count(issued) == 1,
            "Expected one response-issued string ID matching the last GET segment, absent from the request")
    address = candidates[0]
    require(address.split(".")[-1].lower() not in ("state", "status", "code", "ok", "success"),
            "A state or result code is not a record ID")
    read = lookup.rsplit("/", 1)[0] + "/{id}"
    require(rule.get("server_id", address) == address and rule.get("read", read) == read,
            "The ID field or lookup path conflicts with the recording")
    warnings = []
    required = rule.get("required", fields)
    check_schema(required)
    require(set(required) <= set(body), "Missing required field in POST sample")
    if "required" not in rule:
        warnings.append("Confirm required field types in the POST flow")
    else:
        check_fields(required, body)
    aliases = rule.get("aliases", {})
    require(isinstance(aliases, dict) and all(isinstance(v, str) and v in fields for v in aliases.values()),
            "Map create.* or read.* response fields to known POST fields")
    bindings, ambiguous, states, unmapped, id_fields = {}, {}, {}, [], []

    def template(node, prefix):
        mapped = {}
        for name, value in node.items():
            path = prefix + ident(name, "response field")
            require(len(path) <= 512, "Use short response paths")
            if isinstance(value, dict) and value:
                mapped[name] = template(value, path + ".")
            elif value == issued:
                id_fields.append(path)
                mapped[name] = "{{id}}"
            elif name in ("state", "status") and name not in body and isinstance(value, str) and re.fullmatch(
                    r"[A-Za-z][A-Za-z0-9_-]{0,31}", value):
                states[path] = value
                mapped[name] = "{{state}}"
            elif name not in body and name in ("code", "ok", "success") and type(value) in (int, bool):
                mapped[name] = value
            else:
                matches = [k for k, v in body.items() if same_json(v, value)]
                field = aliases.get(path)
                if field:
                    require(field in matches, f"Alias {path} conflicts with the recorded value or type")
                elif name in matches:
                    field = name
                elif len(matches) == 1:
                    field = matches[0]
                if field:
                    bindings[path] = field
                    mapped[name] = "{{input." + field + "}}"
                else:
                    if matches:
                        ambiguous[path] = matches
                    unmapped.append(path)
                    mapped[name] = None
        return mapped

    post = template(created, "create.")
    get = template(result, "read.")
    require(aliases.keys() <= bindings.keys(), "Alias does not point to a bindable response field")
    require(len(set(states.values())) <= 1, "A later state needs an explicit transition, use a full brief")
    initial = ident(rule.get("initial", next(iter(states.values()), "created")), "initial")
    require(not states or initial in states.values(), "Initial state differs from the recording")
    if "initial" not in rule:
        warnings.append("Confirm the initial state for this collection")
    if unmapped:
        warnings.append("Unmapped or ambiguous fields left null: " + ", ".join(unmapped))
    if not any(path.startswith("read.") for path in bindings):
        warnings.append("No POST field could be matched to the lookup")
    spec = validate({"slug": slug, "name": slug, "create": create, "read": read, "server_id": address,
                     "created_status": status, "sample": _example(fields, None, 1), "required": required,
                     "create_response": post, "response": get, "initial": initial, "states": {initial: []},
                     **{k: v for k, v in rule.items() if k in ("states", "actions", "webhook")}})
    # Keep the original values in memory only for the independent assertion check.
    return {"spec": spec, "warnings": warnings, "probe": _probe(spec, fields, bindings), "original": body,
            "sample": {"format": kind, "selected_entries": selected, "skipped_entries": skipped,
                       "bindings": bindings, "state_fields": list(states), "id_fields": id_fields,
                       "unmapped": unmapped, "ambiguous": ambiguous, "headers_ignored": True}}


def _asserted(expected, path, value):
    """Allow an exact dotted assertion or an assertion on an enclosing object."""
    parts = path.split(".")
    for i in range(1, len(parts) + 1):
        node = expected.get(".".join(parts[:i]))
        for k in parts[i:]:
            node = node.get(k) if isinstance(node, dict) else None
        if same_json(node, value):
            return True
    return False


def unverified_aliases(exchange, cases, runs):
    """An inferred rename is only a hypothesis until an authored case distinguishes it."""
    pending = {path: key for path, key in exchange["sample"]["bindings"].items()
               if path.rsplit(".", 1)[-1] != key}
    for case, run in zip(cases, (r for r in runs if r["kind"] == "case")):
        captured = {}
        for step, check in zip(case["steps"], run["checks"]):
            if not check["ok"] or not 200 <= check.get("status", 0) < 300:
                continue
            route = check["route"]
            if route == "create":
                body = step.get("body") or {}
                if "capture" in step:
                    captured["${" + step["capture"] + "}"] = body
            elif check.get("readback"):
                body = captured.get(step["request"][1].rsplit("/", 1)[-1], {})
            else:
                continue
            for path, key in list(pending.items()):
                target, field = path.split(".", 1)
                if target != route or body.get(key) is None or same_json(body[key], exchange["original"][key]):
                    continue
                if sum(same_json(v, body[key]) for v in body.values()) == 1 and _asserted(
                        step["expect"], "body." + field, body[key]):
                    del pending[path]
    return sorted(pending)
