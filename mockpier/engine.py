"""The sandbox state machine. All functions here run inside a room transaction."""
import json
import hashlib
import re
import time
import uuid

from .contract import (Problem, check_fields, ident, match, number, pack, render,
                       require, response, validate)

MAX_ITEMS = 500
MAX_JOBS = 1000
MAX_TRACE = 350


def service(spec):
    return {"spec": spec,
            "resources": {key: service(child) for key, child in spec.get("resources", {}).items()},
            "items": {}, "client": {}, "jobs": [], "events": [],
            "trail": [], "keys": {}, "fault": None, "rule": None, "reject": 0,
            "metrics": {"requests": 0, "errors": 0, "sent": 0, "ignored": 0,
                        "missed": 0, "retry": 0, "applied": 0}}


def services(room):
    for slug, root in room["services"].items():
        yield slug, None, root
        for alias, child in root.get("resources", {}).items():
            yield slug, alias, child


def select(root, alias):
    if alias is None:
        return root
    require(ident(alias, "resource") in root.get("resources", {}), "Unknown resource", 404)
    return root["resources"][alias]


def route(root, method, path):
    if any(r["method"] == method and r["path"] == path for r in root["spec"]["routes"]):
        return root
    for child in root.get("resources", {}).values():
        spec = child["spec"]
        if ((method == "POST" and path == spec["create"])
                or (method == "GET" and match(spec["read"], path) is not None)
                or any(a["method"] == method and match(a["path"], path) is not None for a in spec["actions"])):
            return child
    return root


def enforce_links(root):
    """Parent references and aggregate limits are checked inside the same transaction."""
    for alias, link in root["spec"].get("links", {}).items():
        totals = {}
        for row in root["resources"][alias]["items"].values():
            ref = row["input"].get(link["field"])
            parent = root["items"].get(ref) if isinstance(ref, str) else None
            require(parent, "Unknown parent record", 422)
            if row["state"] in link.get("exclude", []):
                continue
            require(not link.get("states") or parent["state"] in link["states"],
                    "Parent state does not allow this record", 409)
            if "amount" in link:
                amount = row["input"].get(link["amount"])
                limit = parent["input"].get(link["limit"])
                require(type(amount) is int and type(limit) is int and min(amount, limit) > 0,
                        "Expected positive integer amounts", 422)
                totals[ref] = totals.get(ref, 0) + amount
                require(totals[ref] <= limit, "Combined amount exceeds parent limit", 409)


def new_room(templates):
    return {"offset": 0, "services": {k: service(v) for k, v in templates.items()}}


def clock(room):
    return round(time.time() + room["offset"], 3)


def pick(room, key):
    require(key in room["services"], "Unknown service", 404)
    return room["services"][key]


def trace(s, now, kind, text, key="", **info):
    s["trail"].insert(0, {"time": now, "type": kind, "text": text, "id": key, **info})
    del s["trail"][MAX_TRACE:]


def stateful(s):
    require("create" in s["spec"], "This service only has static routes", 409)


def lookup(s, key):
    require(key in s["items"], "Record not found", 404)
    return s["items"][key]


def enqueue(s, job):
    require(len(s["jobs"]) < MAX_JOBS, "Queue limit reached", 409)
    s["jobs"].append({"job": uuid.uuid4().hex, **job})


def notify(s, ob, now, delay=0, copies=1):
    spec = s["spec"]
    payload = response(spec, ob)
    ev = {"event_id": "evt_" + uuid.uuid4().hex[:16], "service": spec["slug"],
          "id": ob["id"], "state": ob["state"], "version": ob["version"],
          "type": spec["slug"] + "." + ob["state"], "created": now}
    default = {**ev, "data": payload}
    ev["body"] = (render(spec["webhook"], {**ob, **ev, "data": payload})
                  if "webhook" in spec else default)
    require(len(pack(ev["body"])) < 65536, "Webhook exceeds 64 KiB")
    s["events"].insert(0, ev)
    del s["events"][100:]
    if not copies:
        s["metrics"]["missed"] += 1
        trace(s, now, "dropped", "Notification suppressed", ob["id"], event=ev["event_id"])
    for _ in range(copies):
        enqueue(s, {"due": now + delay, "kind": "hook", "event": ev, "attempt": 1})
    return ev["event_id"]


def change(s, key, target, now, delay=0, copies=1):
    obj = lookup(s, key)
    previous = obj["state"]
    require(target in s["spec"]["states"][previous], f"Blocked transition {previous} → {target}", 409)
    changes = obj.get("changes")
    if changes is not None:
        # Keep only the decision and delivery instructions, never a copy of the input.
        if len(changes) >= 32:
            obj.pop("changes")
        else:
            changes.append({"state": target, "delay": delay, "copies": copies})
    obj.update(state=target, version=obj["version"]+1, updated=now)
    trace(s, now, "state", f"{previous} → {target}", key, version=obj["version"])
    return notify(s, obj, now, number(delay, 0, 604800), number(copies, 0, 5))


def insert(s, body, now, preset=None):
    spec = s["spec"]
    check_fields(spec["required"], body)
    require(len(pack(body)) <= 16384, "Record exceeds 16 KiB", 413)
    if "server_id" in spec:
        require(spec["server_id"].split(".")[-1] not in body, "ID is assigned by the sandbox", 422)
        key = "mp-" + uuid.uuid4().hex
    else:
        key = ident(body.get(spec["key"]), spec["key"])
    require(key not in s["items"], "ID already exists", 409)
    require(len(s["items"]) < MAX_ITEMS, "Room full. Use a new room", 409)
    obj = {"id": key, "state": preset or spec["initial"], "version": 1, "input": body, "updated": now}
    if preset is None:
        obj["changes"] = []
    s["items"][key] = obj
    trace(s, now, "seed" if preset else "create", obj["state"], key)
    if not preset and s["rule"]:
        rule = s["rule"]
        enqueue(s, {"kind": "rule", "id": key, "due": now + rule["wait"], "rule": rule})
    return obj


def perform(s, method, path, body, now):
    spec = s["spec"]
    # Exact static routes take priority over parameterized lookups.
    for r in spec["routes"]:
        if r["method"] == method and "{" not in r["path"] and path == r["path"]:
            check_fields(r.get("required", {}), body)
            return r.get("status", 200), render(r.get("body", {}), {"input": body, "path": {}})
    if method == "POST" and path == spec.get("create"):
        obj = insert(s, body, now)
        result = render(spec["create_response"], obj) if "create_response" in spec else response(spec, obj)
        return spec.get("created_status", 201), result
    if method == "GET" and "read" in spec:
        params = match(spec["read"], path)
        if params is not None:
            return 200, response(spec, lookup(s, params["id"]))
    for action in spec["actions"]:
        params = match(action["path"], path)
        if method == action["method"] and params is not None:
            key = params["id"]
            change(s, key, action["to"], now)
            return 200, response(spec, lookup(s, key))
    for r in spec["routes"]:
        params = match(r["path"], path)
        if method == r["method"] and params is not None:
            check_fields(r.get("required", {}), body)
            return r.get("status", 200), render(r.get("body", {}), {"input": body, "path": params})
    raise Problem("No matching sandbox route", 404)


def request(s, method, path, body, now, token=None):
    """Cache mutation results by request identity, never by payload alone."""
    require(isinstance(body, dict), "JSON object required", 422)
    lag = 0
    f = s["fault"]
    if f and f["method"] in ("*", method):
        f["left"] -= 1
        if f["left"] == 0:
            s["fault"] = None
        lag = f["ms"]
        trace(s, now, "fault", f"{f['status'] or 'delay'} · {lag} ms", route=path)
        if f["status"]:
            return f["status"], {"error": "Injected fault", "mockpier": True}, lag
    cache = s["keys"]
    if token and method != "GET":
        require(len(token) <= 160, "Idempotency-Key too long")
        canonical = json.dumps([method, path, body], sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        if token in cache:
            old = cache[token]
            require(old["digest"] == digest, "Idempotency-Key reused with a different request", 409)
            trace(s, now, "replay", "Cached response", route=path)
            return old["status"], old["body"], lag
    status, result = perform(s, method, path, body, now)
    require(len(pack(result)) < 300000, "Generated response too large")
    if token and method != "GET" and status < 400:
        cache[token] = {"digest": digest, "status": status, "body": result}
        if len(cache) > 500:
            del cache[next(iter(cache))]
    return status, result, lag


def receive(s, event, now):
    """The example consumer accepts newer versions exactly once per resource."""
    key = event["id"]
    old = s["client"].get(key)
    if old and event["version"] <= old["version"]:
        why = "duplicate" if event["version"] == old["version"] else "stale"
        trace(s, now, "ignored", why, key, version=event["version"])
        s["metrics"]["ignored"] += 1
        return
    s["client"][key] = {"state": event["state"], "version": event["version"],
                        "updated": now, "writes": (old or {}).get("writes", 0) + 1}
    s["metrics"]["applied"] += 1
    trace(s, now, "applied", event["state"], key, version=event["version"])


def finished(s, job, status, now, external=False):
    ev = job["event"]
    data = {"status": status, "event": ev["event_id"], "attempt": job["attempt"]}
    ok = 200 <= status < 300
    trace(s, now, "delivered" if ok else "error", f"{ev['type']} · HTTP {status}", ev["id"], **data)
    s["metrics"]["sent"] += 1
    if ok and not external:
        receive(s, ev, now)
    if not ok and job["attempt"] < 3:
        attempt = job["attempt"] + 1
        wait = 2 if attempt == 2 else 10
        enqueue(s, {"kind": "hook", "due": now + wait, "attempt": attempt, "event": ev})
        s["metrics"]["retry"] += 1
        trace(s, now, "retry", f"Retry in {wait}s", ev["id"], event=ev["event_id"])


def process(s, now, external=False):
    """Advance scheduled work in chronological order, even after a large clock jump."""
    while s["jobs"]:
        job = min(s["jobs"], key=lambda x: x["due"])
        if job["due"] > now:
            return
        when = job["due"]
        if job["kind"] == "hook" and external:
            job["due"] = now + 30  # crash recovery lease
            return job
        s["jobs"].remove(job)
        if job["kind"] == "rule":
            rule = job["rule"]
            obj = lookup(s, job["id"])
            if obj["version"] == 1 and len(s["jobs"]) + rule["copies"] <= MAX_JOBS:
                change(s, job["id"], rule["state"], when, rule["delay"], rule["copies"])
            else:
                trace(s, now, "skipped", "Automatic rule skipped", job["id"])
        else:
            status = 204
            if s["reject"]:
                s["reject"] -= 1
                status = 503
            finished(s, job, status, when)


def seed(s, groups, now):
    require(isinstance(groups, list) and groups, "Provide seed groups")
    spec = s["spec"]
    rows = []
    prefix = "QA-" + uuid.uuid4().hex[:7].upper()
    for g in groups:
        require(isinstance(g, dict) and isinstance(g.get("set", {}), dict), "Invalid seed group")
        state = ident(g.get("state"), "state")
        require(state in spec["states"], "Unknown seed state")
        for _ in range(number(g.get("count", 1), 1, 100)):
            require(len(rows) < 100, "Seed up to 100 at a time")
            body = {**spec["sample"], **g.get("set", {})}
            if "server_id" not in spec:
                body[spec["key"]] = f"{prefix}-{len(rows)+1:03d}"
            obj = insert(s, body, now, state)
            rows.append(response(spec, obj))
            if g.get("notify") is True:
                notify(s, obj, now)
    return {"count": len(rows), "records": rows}


def parse_seed(text, states):
    """Small offline grammar. Never invent an unspecified business state."""
    require(isinstance(text, str) and 0 < len(text) <= 240, "Enter a batch instruction")
    aliases = {"已支付": "paid", "待支付": "pending", "已退款": "refunded", "已签署": "signed",
               "已签约": "signed", "已送达": "delivered", "已完成": "completed", "已取消": "cancelled"}
    found = {dst for token, dst in aliases.items() if token in text}
    found.update(token for token in re.findall(r"[a-z_]+", text.lower()) if token in states)
    require(len(found) == 1 and found <= set(states), "Specify one exact state in the batch instruction")
    state = found.pop()
    total = re.search(r"\d+", text)
    require(total, "Include an integer quantity")
    count = number(int(total.group()), 1, 100)
    groups = []
    for pattern, label in [(r"优惠券|coupons?", "coupon"), (r"积分|points?", "points")]:
        if not re.search(pattern, text, re.I):
            continue
        m = re.search(r"(\d+)\s*(?:个|笔|条)?\s*(?:使用了?|用|with)?\s*(?:" + pattern + ")", text, re.I)
        require(m, "Give a quantity for each discount type")
        qty = number(int(m.group(1)), 1, count)
        groups.append({"state": state, "count": qty, "set": {"discount": label}})
    left = count - sum(g["count"] for g in groups)
    require(left >= 0, "Subtotals exceed requested count")
    if left:
        groups.append({"state": state, "count": left, "set": {"discount": "none"} if groups else {}})
    return groups


def control(room, op, args, external=False):
    now = clock(room)
    if op == "install":
        spec = validate(args.get("spec"))
        slug = spec["slug"]
        require(slug not in room["services"], "Use a new slug to keep the previous service intact", 409)
        require(len(room["services"]) < 32, "Limit is 32 services per room")
        room["services"][slug] = service(spec)
        return {"service": slug}
    if op == "advance":
        room["offset"] += number(args.get("seconds"), 1, 2592000)
        return {"offset": room["offset"]}
    s = select(pick(room, ident(args.get("service"), "service")), args.get("resource"))
    spec = s["spec"]
    if op == "fault":
        status = args.get("status", 503)
        require(type(status) is int and status in (0, 400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 504),
                "Unsupported fault")
        method = args.get("method", "*")
        require(method in ("*", "GET", "POST", "PUT", "PATCH", "DELETE"), "Invalid method")
        s["fault"] = {"status": status, "method": method, "ms": number(args.get("ms", 0), 0, 10000),
                      "left": number(args.get("count", 1), 1, 50)} if not args.get("clear") else None
        return {"fault": s["fault"]}
    stateful(s)
    if op == "seed":
        return seed(s, args.get("groups"), now)
    if op == "parse":
        return {"groups": parse_seed(args.get("text"), spec["states"])}
    if op == "reject":
        require(not external, "Receiver failure simulation requires the built-in receiver")
        s["reject"] = number(args.get("count", 1), 0, 20)
        return {"reject": s["reject"]}
    if op == "rule":
        rule = None
        if not args.get("clear"):
            target = args.get("state")
            require(target in spec["states"][spec["initial"]], "Choose a valid first transition")
            rule = {"state": target, "wait": number(args.get("wait", 0)),
                    "delay": number(args.get("delay", 0)), "copies": number(args.get("copies", 1), 0, 5)}
        s["rule"] = rule
        return {"rule": rule}
    if op == "resend":
        ev = next((e for e in s["events"] if e["event_id"] == args.get("event")), None)
        require(ev, "Event not found", 404)
        enqueue(s, {"due": now, "kind": "hook", "event": ev, "attempt": 1})
        return {"event": ev["event_id"]}
    obj = lookup(s, ident(args.get("id")))
    if op == "transition":
        ev = change(s, obj["id"], args.get("state"), now, args.get("delay", 0), args.get("copies", 1))
        return {"event": ev, "record": response(spec, obj)}
    if op == "sync":
        require(not external, "The client must query its own API in external mode")
        trace(s, now, "sync", "Consumer read latest version", obj["id"])
        receive(s, obj, now)
        return {"record": response(spec, obj)}
    raise Problem("Unknown operation", 404)
