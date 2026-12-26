"""Partner kit builder. Allowlisted source files and one reviewed blueprint, no runtime DB."""
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from .contract import validate

ROOT = Path(__file__).parent
FILES = ["__init__.py", "__main__.py", "contract.py", "engine.py", "store.py", "importer.py",
         "bundle.py", "hooks.py", "server.py", "client.py", "runner.py", "mcp.py",
         "runtime.py", "agent.py", "evidence.py", "host.py", "design.py", "samples.py", "recordings.py",
         "static/index.html", "static/app.js", "static/style.css", "static/mark.svg"]


def pretty(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def requests_for(spec):
    sample = spec.get("sample", {})
    key = "{{mockpierId}}" if spec.get("server_id") else sample.get(spec.get("key"))
    if key:
        yield "POST", spec["create"], sample
        yield "GET", spec["read"].replace("{id}", key), None
        for a in spec["actions"]:
            yield a["method"], a["path"].replace("{id}", key), {}
    for child in spec.get("resources", {}).values():
        yield from requests_for(child)
    for r in spec["routes"]:
        yield r["method"], re.sub(r"\{[^{}]+\}", "sample", r["path"]), r.get("sample", {})


def collection(spec, base=None):
    items = []
    for method, path, body in requests_for(spec):
        request = {"method": method, "url": "{{base}}" + path, "header": []}
        if body is not None and method != "GET":
            request["header"].append({"key": "Content-Type", "value": "application/json"})
            request["body"] = {"mode": "raw", "raw": pretty(body)}
        item = {"name": method + " " + path, "request": request}
        if spec.get("server_id") and method == "POST" and path == spec["create"]:
            # Only the validated field names enter this fixed local collection script.
            parts = json.dumps(spec["server_id"].split("."))
            item["event"] = [{"listen": "test", "script": {"type": "text/javascript", "exec": [
                'pm.collectionVariables.unset("mockpierId");',
                'if (pm.response.code >= 200 && pm.response.code < 300) {',
                f'  const id = {parts}.reduce((o, k) => o[k], pm.response.json());',
                '  if (typeof id !== "string" || !/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/.test(id)) throw Error("Missing ID");',
                '  pm.collectionVariables.set("mockpierId", id);',
                '}',
            ]}}]
        items.append(item)
    return {
        "info": {"name": spec["name"] + " · MockPier",
                 "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "variable": [{"key": "base", "value": base or "http://127.0.0.1:7319/s/demo/" + spec["slug"]}],
        "item": items,
    }


def kit(spec, cases=()):
    spec = validate(spec)
    slug = spec["slug"]
    output = io.BytesIO()
    contract = pretty(spec).encode()
    digest = hashlib.sha256(contract).hexdigest()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            z.writestr("mockpier/" + name, (ROOT / name).read_bytes())
        for name in ("start.py", "start.cmd", "host.cmd", "LICENSE"):
            z.writestr("mockpier/kit/" + name, (ROOT / "kit" / name).read_bytes())
            z.writestr(name, (ROOT / "kit" / name).read_bytes())
        z.writestr("mockpier/templates/" + slug + ".json", contract)
        z.writestr("postman_collection.json", pretty(collection(spec)))
        z.writestr("CONTRACT.sha256", digest + "  mockpier/templates/" + slug + ".json\n")
        if cases:
            lines = ["Synthetic acceptance scenarios / 合成数据验收用例"]
            for index, case in enumerate(cases, 1):
                filename = f"cases/{index:02}.json"
                z.writestr(filename, pretty({"service": slug, **case}))
                lines.extend(["", case["name"], f"python -m mockpier check --local --case {filename}"])
            z.writestr("REPLAY.txt", ("\n".join(lines) + "\n").encode("utf-8-sig"))
        first = list(requests_for(spec))[0]
        z.writestr("START-HERE.txt", f"""MockPier  /  {slug}
Local API sandbox  ·  本地联调环境

1. 解压。电脑需有 Python 3.10 或以上版本，运行时不需要安装任何第三方库。
   Windows 双击 start.cmd，macOS / Linux 执行 python3 start.py。
   要长期运行，可执行 python -m mockpier host --data ./state，Windows 也可双击 host.cmd。
   请选择一种启动方式。同一台电脑上不同交付包请用不同的数据目录和端口。
2. 控制台 http://127.0.0.1:7319 。切换到中文后，先试发请求。
3. 将测试客户端的服务地址改成 http://127.0.0.1:7319/s/demo/{slug}
   第一个请求为 {first[0]} {first[1]}。可以直接导入 postman_collection.json。
4. 在另一个终端执行 python -m mockpier check 即可进行冒烟测试。
   每次测试使用单独的空间。关闭后默认清空本次运行的测试数据。
5. 如需把通知送到自己的本机测试程序，先设置一次性环境变量 MOCKPIER_TEST_SECRET，
   用 python -m mockpier serve --sink http://127.0.0.1:9000/hook 启动。
   默认只对 demo 空间生效。时间戳和签名规则见下文。

Extract and run python3 start.py (Python 3.10+). No dependency install.
Use the included Postman collection or point your test client's base URL at
http://127.0.0.1:7319/s/demo/{slug}
The web console controls test states. Run python -m mockpier check for a smoke test.
Optional HTTP callbacks use a disposable test secret of 16+ characters.
X-MockPier-Signature = sha256= + hex HMAC-SHA256(secret, X-MockPier-Time + "." + raw_body).
Use the exact UTF-8 bytes. Verify the timestamp and de-duplicate event IDs.

Only fictional data. This is a simulation, with no payments, identity checks or production access.
本工具仅用于模拟和测试，不发生真实交易。请使用虚构数据，切勿输入真实凭据。
Contract SHA-256  {digest}
""".encode("utf-8-sig"))
    return output.getvalue()
