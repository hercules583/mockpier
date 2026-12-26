"""Conservative, offline draft generator for JSON APIs and short endpoint lists."""
import copy
import json
import re
from pathlib import Path
from .samples import from_exchange
from .recordings import from_recording, is_recording
from .contract import METHODS, KINDS, require, Problem, valid_path, validate, unpack


def read_document(path):
    path = Path(path)
    require(path.stat().st_size < 5_000_000, "Use a document below 5 MB")
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise Problem("PDF input requires the optional pypdf package")
        pages = PdfReader(str(path)).pages
        require(len(pages) <= 100, "Use a PDF of at most 100 pages")
        return "\n".join(p.extract_text() or "" for p in pages)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError:
            raise Problem("YAML input requires the optional PyYAML package")
        try:
            require(not any(isinstance(t, yaml.tokens.AliasToken) for t in yaml.scan(text)),
                    "YAML aliases are not supported")
            return json.dumps(yaml.safe_load(text), default=str)
        except yaml.YAMLError as exc:
            raise Problem("Invalid YAML") from exc
    return text


def resource_name(path, slug, taken):
    stem = re.sub(r"[^A-Za-z0-9]+", "-", path.strip("/")).strip("-")[:54] or "resource"
    alias = stem
    index = 2
    while alias == slug or alias in taken:
        alias = f"{stem}-{index}"
        index += 1
    return alias


def draft(source, slug="partner", bind=True):
    """Do not copy hosts, credentials, descriptions, or example values into the draft."""
    if isinstance(source, str):
        source = source.strip()
        if not source.startswith("{"):
            blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", source, re.S)
            block = next((b for b in blocks if '"paths"' in b), None)
            if block:
                source = block
            else:
                paths = {}
                for method, path in re.findall(r"\b(GET|POST|PUT|DELETE|PATCH)\s+(/[^\s`?#]+)", source):
                    if valid_path(path):
                        paths.setdefault(path, {})[method.lower()] = {}
                source = {"paths": paths}
        if isinstance(source, str):
            source = unpack(source)
    if is_recording(source):
        require(bind, "Recorded collections require stateful mode")
        exchange = from_recording(source, slug, {})
        return {k: exchange[k] for k in ("spec", "warnings", "sample")}
    if isinstance(source, dict) and "request" in source and "response" in source:
        require(bind and set(source) == {"request", "response"},
                "Import a single request/response pair in stateful mode. Use design for additional rules")
        exchange = from_exchange(source, slug, {})
        return {k: exchange[k] for k in ("spec", "warnings", "sample")}
    require(isinstance(source, dict) and isinstance(source.get("paths"), dict),
            "Provide OpenAPI JSON or lines such as POST /orders")
    warnings = set()
    budget = [5000]

    def resolve(obj):
        if not isinstance(obj, dict):
            return {}
        ref = obj.get("$ref")
        if not ref:
            return obj
        if not isinstance(ref, str) or not ref.startswith("#/"):
            warnings.add("Remote and file references skipped")
            return {}
        node = source
        for k in ref[2:].split("/"):
            if not isinstance(node, dict):
                return {}
            node = node.get(k.replace("~1", "/").replace("~0", "~"))
        if not isinstance(node, dict) or "$ref" in node:
            warnings.add("Unresolved references skipped")
            return {}
        return node

    def example(schema, depth=0):
        budget[0] -= 1
        require(budget[0] > 0, "Schema too large. Split the document by service")
        if depth > 6:
            warnings.add("Recursive or deeply nested fields truncated")
            return None
        s = resolve(schema)
        if "properties" in s or s.get("type") == "object":
            return {k: example(v, depth+1) for k, v in s.get("properties", {}).items()}
        if s.get("type") == "array":
            return [example(s.get("items"), depth+1)]
        if any(k in s for k in ("allOf", "oneOf", "anyOf")):
            warnings.add("Compose union schemas manually")
        return {"integer": 1, "number": 1.0, "boolean": True}.get(s.get("type"), "sample")

    def schema(obj):
        node = resolve(obj)
        data = node.get("content", {}).get("application/json", {})
        return resolve(data.get("schema", node.get("schema", {})))

    routes = []
    for path, methods in source["paths"].items():
        if not valid_path(path):
            warnings.add("Unsupported paths skipped")
            continue
        for method, op in resolve(methods).items():
            if method.upper() not in METHODS or not isinstance(op, dict):
                continue
            req = schema(op.get("requestBody"))
            for p in op.get("parameters", []):
                if resolve(p).get("in") == "body":
                    req = schema(p)
            fields = {}
            for key in req.get("required", []):
                kind = resolve(req.get("properties", {}).get(key)).get("type")
                fields[key] = kind if kind in KINDS else "any"
            ok = next(((int(k), schema(v)) for k, v in op.get("responses", {}).items()
                       if re.fullmatch(r"2\d\d", str(k))), (200, {}))
            routes.append({"method": method.upper(), "path": path, "status": ok[0],
                           "sample": example(req) if req else {}, "required": fields,
                           "body": example(ok[1]) if ok[1] else {"ok": True}})
    require(routes, "No routes found. Paste OpenAPI JSON or METHOD /path lines")
    spec = {"slug": slug, "name": slug.replace("-", " ").title(), "routes": routes}
    # Bind every supported flat POST/GET-by-ID pair. Business rules remain explicit.
    pairs = [(a, b) for a in routes for b in routes if a["method"] == "POST"
             and b["method"] == "GET" and "{" not in a["path"]
             and re.fullmatch(re.escape(a["path"]) + r"/\{[\w-]+\}", b["path"])]
    for index, (create, read) in enumerate(pairs if bind else []):
        if index == 0:
            resource = spec
        else:
            alias = resource_name(create["path"], spec["slug"], spec.get("resources", {}))
            resource = {"slug": alias, "name": alias.replace("-", " ").title()}
            spec.setdefault("resources", {})[alias] = resource
        fields = create["required"]
        sample = copy.deepcopy(create["sample"])
        require(isinstance(sample, dict), "Use static mode for array request bodies")
        path_id = read["path"].split("/")[-1][1:-1]
        candidates = [k for k, v in sample.items() if k.lower().endswith("id") and isinstance(v, str)]
        key = next((k for k in (path_id, "id") if k in candidates), None)
        if not key and len(candidates) == 1 and path_id == "id":
            key = candidates[0]
        if not key:
            key = path_id if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", path_id) else "id"
            if key in sample:
                key = "sandbox_id"
                require(key not in sample, "Ambiguous ID fields. Review the request key")
            warnings.add("Added a synthetic ID. Check the request key before publishing")
        sample[key] = "TEST-001"
        for k in fields:
            sample.setdefault(k, "sample")
        resource.update(create=create["path"], read=create["path"] + "/{id}", key=key, required=fields,
                    sample=sample, created_status=create["status"] if create["status"] != 204 else 201,
                    initial="pending", states={"pending": ["succeeded", "failed"], "succeeded": [], "failed": []})
        pattern = read["body"]
        if isinstance(pattern, dict) and pattern != {"ok": True}:
            for k in list(pattern):
                if k.lower() in ("id", key.lower()):
                    pattern[k] = "{{id}}"
                elif k.lower() in ("status", "state"):
                    pattern[k] = "{{state}}"
                elif k in sample:
                    pattern[k] = "{{input." + k + "}}"
            resource["response"] = pattern
        routes.remove(create)
        routes.remove(read)
        warnings.add(f'{create["path"]} uses {key}. Confirm states and responses')
    if "resources" in spec:
        warnings.add("Independent resources. Declare parent IDs and amount constraints explicitly in links")
    if routes:
        warnings.add(f"{len(routes)} route(s) return static samples")
    warnings.add("Generated placeholders only. Verify types, values, errors and authentication")
    return {"spec": validate(spec), "warnings": sorted(warnings)}
