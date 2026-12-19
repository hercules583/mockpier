"""Minimal stdio MCP server. Tools are restricted to one local room and service."""
import json
import sys
from pathlib import Path

from . import __version__
from .client import Client
from .contract import METHODS, require, ident, valid_path


VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
S = {"type": "string"}
I = {"type": "integer"}
TOOLS = {
    "inspect": ("Describe the configured sandbox and recent simulated records.", {}, []),
    "request": ("Call a relative path on this simulated provider. Inspect the returned HTTP status.",
                {"method": {"type": "string", "enum": list(METHODS)}, "path": S,
                 "body": {"type": "object"}, "key": S}, ["method", "path"]),
    "replay": ("Extract a minimized regression from a changed API record. Re-run against the sample client.",
               {"id": S}, ["id"]),
    "transition": ("Move a synthetic record to a permitted state. Delay in seconds, copies 0..5.",
                   {"id": S, "state": S, "delay": I, "copies": I}, ["id", "state"]),
    "advance": ("Advance the room clock by seconds.", {"seconds": I}, ["seconds"]),
    "seed": ("Prepare synthetic fixtures. Each group specifies state, count, and optional set fields.",
             {"groups": {"type": "array", "items": {"type": "object",
                  "properties": {"state": S, "count": I, "set": {"type": "object"},
                                 "notify": {"type": "boolean"}}, "required": ["state"]}}}, ["groups"]),
    "fault": ("Inject a service error or delay on the next calls.",
              {"method": S, "status": I, "count": I, "ms": I}, ["status"]),
    "rule": ("Automatically change future records after creation.",
             {"state": S, "wait": I, "copies": I, "delay": I}, ["state"]),
    "check": ("Run an isolated, disposable example-client smoke test.", {}, []),
}


for tool in ("transition", "seed", "rule", "fault"):
    TOOLS[tool][1]["resource"] = {"type": "string", "description": "Optional child resource alias from inspect"}


def config(room, service, port=None, templates=None):
    """Generate a portable-to-any-cwd command. No client config files are changed."""
    args = ["-I", str(Path(__file__).with_name("agent.py").resolve()),
            "--room", ident(room), "--service", ident(service)]
    if port is not None:
        args += ["--port", str(port)]
    if templates:
        args += ["--templates", str(Path(templates).resolve())]
    return {"mcpServers": {"mockpier": {"command": sys.executable, "args": args}}}


def reply(message, client):
    method = message.get("method")
    if method == "initialize":
        proposed = message.get("params", {}).get("protocolVersion")
        return {"protocolVersion": proposed if proposed in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {}}, "serverInfo": {"name": "mockpier", "version": __version__}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": k, "description": desc,
                "inputSchema": {"type": "object", "properties": fields, "required": required,
                                "additionalProperties": False}}
                for k, (desc, fields, required) in TOOLS.items()]}
    if method != "tools/call":
        raise LookupError()
    try:
        p = message["params"]
        key, args = p["name"], p.get("arguments", {})
        if key not in TOOLS or not isinstance(args, dict) or set(args) - set(TOOLS[key][1]):
            raise ValueError("Unknown tool or fields")
        if not set(TOOLS[key][2]) <= set(args):
            raise ValueError("Missing required fields")
        if key == "inspect":
            snap = client.snapshot()
            s = snap["services"].get(client.service)
            require(s, "Unknown service. Available: " + ", ".join(snap["services"]))
            data = {"base": client.base_url, "receiver": "external" if snap["external"] else "example", "spec": s["spec"], "metrics": s["metrics"],
                    "records": list(s["items"].values())[-20:], "trail": s["trail"][:15],
                    "resources": {alias: {"records": list(child["items"].values())[-10:],
                                          "metrics": child["metrics"]}
                                  for alias, child in s.get("resources", {}).items()}}
        elif key == "request":
            path = args["path"]
            require(args["method"] in METHODS and valid_path(path) and "{" not in path,
                    "Use a concrete relative sandbox path such as /orders/A1")
            status, body = client.api(args["method"], path, args.get("body"), args.get("key"))
            data = {"status": status, "body": body}
        elif key == "replay":
            data = client.command("case", **args)
        else:
            data = client.command(key, **args)
        return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
    except ConnectionRefusedError:
        return {"isError": True, "content": [{"type": "text", "text":
                "No server at the selected port. Omit --port for an isolated sandbox, or start serve."}]}
    except Exception as error:
        return {"isError": True, "content": [{"type": "text", "text": str(error)}]}


def serve(room, service, port):
    client = Client(room, service, port)
    for line in sys.stdin.buffer:
        result = {"jsonrpc": "2.0", "id": None}
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise ValueError("Expected JSON-RPC object")
            if "id" not in msg:
                continue
            result["id"] = msg["id"]
            result["result"] = reply(msg, client)
        except LookupError:
            result["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            result["error"] = {"code": -32600, "message": "Invalid request"}
        print(json.dumps(result), flush=True)
