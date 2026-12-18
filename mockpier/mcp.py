"""Minimal stdio MCP server. Tools are restricted to one local room and service."""
import json
import sys
from .client import Client

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
S = {"type": "string"}
I = {"type": "integer"}
TOOLS = {
    "inspect": ("Describe the configured sandbox and recent simulated records.", {}, []),
    "transition": ("Move a synthetic record to a permitted state. Delay in seconds, copies 0..5.",
                   {"id": S, "state": S, "delay": I, "copies": I}, ["id", "state"]),
    "advance": ("Advance the room clock by seconds.", {"seconds": I}, ["seconds"]),
    "seed": ("Prepare synthetic fixtures. Each group specifies state, count, and optional set fields.",
             {"groups": {"type": "array", "items": {"type": "object"}}}, ["groups"]),
    "fault": ("Inject a service error or delay on the next calls.",
              {"method": S, "status": I, "count": I, "ms": I}, ["status"]),
    "rule": ("Automatically change future records after creation.",
             {"state": S, "wait": I, "copies": I, "delay": I}, ["state"]),
    "check": ("Run an isolated, disposable example-client smoke test.", {}, []),
}


def reply(message, client):
    method = message.get("method")
    if method == "initialize":
        proposed = message.get("params", {}).get("protocolVersion")
        return {"protocolVersion": proposed if proposed in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {}}, "serverInfo": {"name": "mockpier", "version": "0.1.0"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": k, "description": desc,
                "inputSchema": {"type": "object", "properties": fields, "required": required,
                                "additionalProperties": False}}
                for k, (desc, fields, required) in TOOLS.items()]}
    if method != "tools/call":
        raise LookupError()
    p = message["params"]
    key, args = p["name"], p.get("arguments", {})
    try:
        if key not in TOOLS or not isinstance(args, dict) or set(args) - set(TOOLS[key][1]):
            raise ValueError("Unknown tool or fields")
        if not set(TOOLS[key][2]) <= set(args):
            raise ValueError("Missing required fields")
        if key == "inspect":
            s = client.service_data()
            data = {"base": client.base_url, "spec": s["spec"], "metrics": s["metrics"],
                    "records": list(s["items"].values())[-20:], "trail": s["trail"][:15]}
        else:
            data = client.command(key, **args)
        return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}
    except Exception as error:
        return {"isError": True, "content": [{"type": "text", "text": str(error)}]}


def serve(room, service, port):
    client = Client(room, service, port)
    for line in sys.stdin.buffer:
        result = {"jsonrpc": "2.0", "id": None}
        try:
            msg = json.loads(line)
            if "id" not in msg:
                continue
            result["id"] = msg["id"]
            result["result"] = reply(msg, client)
        except LookupError:
            result["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            result["error"] = {"code": -32600, "message": "Invalid request"}
        print(json.dumps(result), flush=True)
