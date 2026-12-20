# MockPier integration reference

[Quick start](../README.md) · [中文操作说明](../README.zh-CN.md)

## Choose an integration point

MockPier simulates a dependency on the same host as a test process. Replace the external service URL in **test configuration**. Route an integration adapter to the sandbox if the application uses a fixed SDK or a proprietary protocol. Never switch off production verification. A test running in a container needs a sandbox in the same network namespace to use loopback.

Start with `python -m mockpier serve`. The dashboard, simulation API and controller share `http://127.0.0.1:7319`. Keep that port private. A URL contains two names.

- **Room** isolates data, faults, test time, receiver state and installed services. Default `demo`. Pass a different room in each parallel test.
- **Service** selects a blueprint. A new room starts with the launch templates. A new definition installed in a running room stays in that room. Start with `--templates folder` to use your own directory of JSON services in every new room.

A payment client points to `http://127.0.0.1:7319/s/demo/pay`. Its simulated requests look like this.

```sh
curl -s http://127.0.0.1:7319/s/demo/pay/orders \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: attempt-1' \
  -d '{"order_id":"O42","amount":5900,"currency":"CNY"}'

curl -s http://127.0.0.1:7319/api/demo/transition \
  -H 'Content-Type: application/json' -H 'X-MockPier: local' \
  -d '{"service":"pay","id":"O42","state":"paid","copies":3,"delay":1800}'

curl -s http://127.0.0.1:7319/s/demo/pay/orders/O42

curl -s http://127.0.0.1:7319/api/demo/advance \
  -H 'Content-Type: application/json' -H 'X-MockPier: local' -d '{"seconds":1800}'
```

The order becomes paid immediately. The three copies are only delivered after the delay. **Advance** adds seconds to the whole room. It does not move the OS clock, external timers or HTTP response latency. The in-process example client ignores older or equal versions. Use your own receiver to test your code.

## From document to runnable kit

```sh
python -m mockpier import examples/partner.json --slug invoice > invoice.json
python -m mockpier pack invoice.json --out invoice-kit.zip
```

Use a UTF-8 terminal for redirection. Older Windows PowerShell versions may save redirected output as UTF-16. The dashboard avoids this step. ZIP export refuses to overwrite a file. Each generated kit includes a new copy of this runtime, so review the sender and source before running code.

OpenAPI 3 JSON and Swagger 2 JSON use a subset of body schemas, first numeric 2xx responses and local references. The importer creates synthetic field values and binds each supported flat POST collection and GET-by-ID pair to a separate state machine. Inspect ID choices, especially foreign keys. Parent constraints are explicit. Remaining routes use static responses. `--static` disables promotion. No live provider calls are made.

Markdown and plain text may contain a fenced JSON block or lines such as `POST /invoices`. Optional CLI support for YAML and text-based PDFs uses `python -m pip install ".[importers]"`. Only endpoint patterns and fenced JSON are recognized in document text. No image OCR, general language model, nested security schemes, multipart, streaming, remote references or automatic inference of business rules. Large definitions should be split by domain.

## Start with one POST exchange

Use a [fictional exchange](../examples/print.sample.json) as input to `design` or `import`. The request object has `method`, `path` and `body`. The response object has the numeric HTTP `status` and `body`. The endpoint must be a literal relative ASCII POST path. Input never causes a call to the original provider.

```sh
python -m mockpier design examples/print.sample.json --out .mockpier-draft
```

Expect exit 2. The draft already serves a stateful POST and GET-by-ID. Replay its two writes and two reads in a temporary process.

```sh
python -m mockpier check --spec .mockpier-draft/templates/partner.json --case .mockpier-draft/sample-probe.json
```

The probe uses new IDs, quantities and flags. It can detect crossed records. It cannot decide whether a shop ID is the business key or whether zero copies should be rejected. Its result appears under `kind: probe` and does not count toward `tests` or `first_assertion`.

| Input | Rule |
| --- | --- |
| Request | Use a flat JSON object with up to 100 named string, number or boolean values. Use simple identifier keys. Request values are replaced with synthetic values. |
| Identity and lookup | A single string ID candidate is suggested. Multiple or missing candidates get a temporary `mockpier_id` and a warning. Confirm `key`, the actual GET `read` path with `{id}` and `required` types in the original POST flow. The key is always required. |
| Response | Provide a 2xx JSON object with a body. Same-name fields with exactly equal types and values bind to input, even inside nested objects. A response-only `status` or `state` may supply one short initial state label. Confirm `initial` explicitly. Numeric integer or boolean envelope fields named `code`, `ok` or `success` can remain literal. |
| Uncertainty | Unmatched fields become null with a path in `report.sample.unmapped` and block automated delivery. Headers are ignored and nonempty headers require review. Use a full design for renamed fields, nested request objects, arrays, server-generated IDs, multiple state fields or distinct create/read responses. |
| Privacy | Remove credentials, personal data, identifying paths, sensitive state labels and codes first. Paths, field names, status labels, supported envelope flags and codes are preserved. Explicit brief content and test bodies can ship with the ZIP. |

For acceptance, keep the original sample and add a [partial brief](../examples/print.rules.json). The example assumes a 409 conflict for a duplicate, a POST cancel action and a GET response shaped like the original creation result. Apply those choices only when they match your provider. Each case needs an independent expected result. Repeat a business operation and check the resulting record after a rejection.

```sh
python -m mockpier design examples/print.sample.json --brief examples/print.rules.json --out .mockpier-print
python -m mockpier check --spec .mockpier-print/templates/press.json --case .mockpier-print/cases/01.json
python examples/measure_print.py
```

An agent can use `--brief -` to send just the JSON rules on stdin or pass a single object with `request`, `response`, `flows` and `tests` to `design -`. Never supply both stdin arguments. One sample can confirm one collection. Use a full brief for linked collections. The probe, smoke test and authored cases run in separate spaces.

### A complete service definition

Save this JSON in its own directory or paste it into **Partner kits → Review and add**.

```json
{
  "slug": "approval",
  "name": "Approvals",
  "zh": "审批",
  "create": "/requests",
  "read": "/requests/{id}",
  "key": "ref",
  "required": {"ref":"string","quantity":"positive"},
  "sample": {"ref":"REQ-10","quantity":2},
  "initial": "waiting",
  "states": {"waiting":["approved","rejected"],"approved":[],"rejected":[]},
  "response": {"reference":"{{id}}","status":"{{state}}","qty":"{{input.quantity}}"},
  "webhook": {"key":"{{event_id}}","revision":"{{version}}","result":"{{data}}"},
  "routes": [
    {"method":"GET","path":"/plans/{plan}","body":{"name":"{{path.plan}}","available":true}}
  ]
}
```

- `create` is a literal POST path. `read` is a GET path with one `{id}`. Put the ID in a top-level field named by `key`. Names and IDs use 1–64 ASCII letters, digits, hyphens and underscores, beginning with a letter or digit.
- `states` lists legal next states. Empty lists are terminal. `actions` lets the simulated API trigger transitions, e.g. `{"method":"POST","path":"/orders/{id}/refund","to":"refunding"}`. A controller transition outside the graph returns 409. Fixtures may start in any declared state.
- Required input types are `string`, `positive` (integer greater than zero), `integer`, `number`, `boolean`, `array`, `object` and `any` (non-null). The input is a JSON object. Other fields are accepted. Validation errors return 422. Unknown records and routes return 404. Templates do not validate a complete JSON Schema.
- `response` maps the creation and lookup result. `created_status` defaults to 201. `variants` can replace the response for selected states. A placeholder must be the **entire** string. Values keep their JSON types. Paths use dot notation and missing values become null. No code is evaluated. `{{input}}` contains submitted fields, `{{id}}` the identifier, `{{state}}` the state and `{{version}}` a monotonically increasing version. `{{path.name}}` is available for named static path parameters.
- A service may consist of `slug`, `name` and `routes` alone. Each route specifies `method`, `path`, optional `required`, `sample`, `status` and `body`. Static paths take priority over parameterized reads. Methods are GET, POST, PUT, PATCH and DELETE. Query strings are ignored.
- Clients may set `Idempotency-Key` for mutations. The first successful response for that key is cached per room, service and resource. A different request under the same key returns 409. Capacity is 500 keys. Use unique IDs.
- The selected service definition is exported as written, including any examples you add. Check for sensitive fields, test secrets, internal names and real URLs before distributing. The checksum verifies file consistency, not sender identity.

## Control API

Submit JSON via `POST /api/{room}/{operation}` with `X-MockPier: local` and `Content-Type: application/json`. Equivalent Python calls use `Client(room, service).command(operation, **fields)`. Include `"service":"pay"` in raw HTTP commands targeting one service.

| Operation | Fields | Effect |
| --- | --- | --- |
| `transition` | `id`, `state`, optional `delay` seconds, `copies` 0–5 | Update provider now. Send zero or more callbacks. Copies share an event ID. |
| `advance` | `seconds` | Jump the room clock, up to 30 days at a time. |
| `rule` | `state`, optional `wait`, `copies`, `delay` or `clear:true` | For future creates only, move to a valid next state. Skips manually changed records. |
| `fault` | `method`, `status`, `count`, `ms` or `clear:true` | Fail matching calls before the mutation. Set status 0 to commit normally, then delay the response up to 10,000 ms. |
| `reject` | `count` | Fail that many deliveries to the built-in example receiver. |
| `resend` | `event` | Redeliver the original event snapshot, even if the record has moved on. |
| `sync` | `id` | Let the built-in example client catch up from the current record. |
| `parse` | `text` | Preview simple English or Chinese count and discount groups. Check before using. |
| `seed` | `groups` such as `[{"state":"paid","count":3,"set":{"discount":"coupon"}}]` | Insert up to 100 synthetic records atomically. Optional `notify:true` per group sends events. |
| `import` | `source`, `slug`, `bind` | Generate a reviewable draft. |
| `install` | `spec` | Add a validated, uniquely named contract in one room. |
| `case` | `service`, `id` | Rebuild 1–32 transitions of an API-created record with the contract sample, then check it in an isolated room. Returns `case` and `result`. |
| `check` | `service` | Run isolated smoke checks against the local simulator and sample client. |
| `fork` | `service`, optional `ttl` | New temporary room with the source contracts. No records, faults, pending jobs or callback destination are copied. |
| `remove` | `confirm` equal to the room name | Delete an entire test room and queued jobs. A delivery already in progress cannot be recalled. |

`GET /api/{room}` returns a snapshot including input data. Download the current kit, contract, Postman collection or activity report with `GET /api/{room}/{kit|spec|postman|report}/{service}`. Reports omit original request bodies but contain paths and IDs. Review before sharing.

## Signed test webhooks

This example uses two independent localhost HTTP servers. Run each command in a separate terminal from the checkout. Set the same **disposable** test value in both terminals. Never use a provider's key. This test receiver is for the default payment event shape.

```sh
# Terminal 1. Generate or choose any throwaway string of at least 16 characters.
export MOCKPIER_TEST_SECRET='temporary-local-demo-only'
python examples/merchant.py --fail-first

# Terminal 2
export MOCKPIER_TEST_SECRET='temporary-local-demo-only'
python -m mockpier serve --sink http://127.0.0.1:9000/hook
```

Windows PowerShell users set `$env:MOCKPIER_TEST_SECRET = 'temporary-local-demo-only'` in both windows instead of `export`. In the dashboard select **Scenarios → Duplicates**. The first request fails with 503. The merchant accepts later deliveries exactly once. For an automated demonstration run `python -m unittest discover -s tests -p test_http.py -v`.

Only the configured `--sink-room` (default `demo`) sends HTTP notifications. All other rooms use the example in-memory client. Callback destinations cannot be taken from an incoming request, webhook payload or uploaded document. Only an operator-supplied literal `http://127.0.0.1:PORT/path` is allowed. No redirects or forwarded production traffic.

- Event body defaults to `event_id`, `type`, `service`, `id`, `state`, `version`, `created` and `data`. A `webhook` template may remap it. Include stable IDs and versions for deduplication.
- `X-MockPier-Event` contains the event ID. `X-MockPier-Time` is the real Unix timestamp in seconds. `X-MockPier-Signature` is `sha256=` followed by lowercase hexadecimal HMAC-SHA256 over the timestamp, a literal dot and the exact raw body bytes. Verify freshness and signature before trusting input. This is a MockPier test convention only.
- Non-2xx and connection errors receive at most two retries, after 2 and 10 simulated seconds. An HTTP transport error appears as status 0. HTTP delivery is asynchronous and sequential. Fast-forwarding cannot complete an in-flight network call. Delivery is at least once in the presence of crash recovery, so consumers need deduplication.
- When using an external receiver, **inspect your application** or use its test API for final assertions. The dashboard does not read your business database.

## Automation and evidence

Run `python -m mockpier check --case examples/late-payment.json --keep --junit checks.xml --json evidence.json`. See [the seven-step example](../examples/late-payment.json). A step can issue a sandbox request, run a control operation or assert against a service snapshot. Assertions match exact JSON types and paths. The first failure stops the journey and produces a nonzero exit code. `--keep` retains the disposable room for investigation. Check rooms do not send HTTP callbacks to your external receiver.

The [Python example](../examples/automation.py) shows where to plug in a Playwright checkout action. A browser can drive your UI while the Python client controls the sandbox. Set the application's test provider URL in advance.

## Connect an agent

Run `python -m mockpier mcp --print-config` in the checkout. Copy the generated JSON into a compatible stdio client. The absolute command works from a different current directory. Use `--templates path/to/templates --service seats` for a custom sandbox. Without a port, the MCP process owns an in-memory loopback server that ends when stdin closes. **Migration from 0.1** — specify `--port 7319` to keep using an existing server. An unavailable explicit port never creates a substitute.

Tools are `inspect`, `request`, `seed`, `transition`, `advance`, `fault`, `rule`, `check` and `replay`. The client is scoped to one service and room. Use `request` with a concrete relative path only. Choose a child with `resource` on state, fixture or fault operations. The `replay` tool handles a primary record. For linked scenarios use a full case. Inspect results can include sample records.

## Persistent host

Run `python -m mockpier host` in its own terminal on the test machine. It binds to 127.0.0.1 on port 7319 and uses `~/.mockpier/state.sqlite`. On Windows `host.cmd` uses a separate `.mockpier-state` directory beside the launcher. Supply `--data path` and `--port N` to separate hosts. The host remains in the foreground. Keep the process alive independently of your agent. [An optional systemd user unit](../deploy/mockpier.service) assumes a checkout under `~/mockpier` and Python 3.10+ at `/usr/bin/python3`. Adjust paths first. No service manager is installed automatically.

1. Wait for `python -m mockpier status --wait 10` and verify `persistent: true`. `GET /ready` checks the scheduler and database. `GET /health` only indicates that the HTTP process is up.
2. Run `python -m mockpier design examples/seats.design.json --out .mockpier-run --install`. A matching definition is reused without resetting data. A conflicting slug, an external delivery room or a temporary fork is rejected. After `--install` the workspace `postman.json` and live collection export use the actual host port, room and service. A standalone ZIP keeps its own launch defaults. A fresh DB uses startup templates for new rooms. Existing rooms keep their own installed definitions.
3. Use `http://127.0.0.1:7319/s/demo/seats` as the base URL. For isolated test workers use the Python example below or `python -m mockpier fork --room demo --service seats --ttl 900`. The returned base URL is specific to the worker. Only use an isolated URL for the duration of that test.
4. Restart with the same data directory and delivery settings. Pending deliveries resume. Receivers must deduplicate repeated deliveries. The process lock prevents a second MockPier host using the same local DB. Avoid network filesystems.

```python
from mockpier.client import Client

with Client("demo", "seats").isolated(ttl=900) as run:
    code, workshop = run.api("POST", "/workshops", {"workshop_id":"W1", "capacity":6})
    assert code == 201
    assert run.api("POST", "/workshops/W1/open")[1]["status"] == "open"
```

An isolated room copies the source's definitions, starts empty and uses the example receiver. On context exit it is removed. A crashed worker leaves a lease expiring after 1–86400 wall-clock seconds. Fast-forward has no effect on leases. Expired worker URLs return 410. Regular rooms are retained. Hosts are local and unauthenticated.

## Verify a business counter

Start the independent example receiver in the signed webhook section with a disposable secret. Run the following in a second shell with the same test secret. This command starts its own temporary provider.

```sh
python -m mockpier verify --sink http://127.0.0.1:9000/hook --observe "http://127.0.0.1:9000/orders/{id}" --field writes --json -
```

For a compatible test application, provide a local test webhook and a read-only endpoint returning an integer, including zero before the first delivery. The probe reads the counter, creates one synthetic record, sends the same signed event three times, checks delivery, waits 300 ms by default and reads the counter again. It expects a delta of one. Options include `--id`, `--spec`, `--state`, `--copies` and `--settle-ms`. Use a fresh disposable ID and an appropriate observation window. A test application can record test data. Neither a success nor a failure can prove what will happen after that window. Exit codes for a valid probe are 0 for a match, 1 for a mismatch and 2 for an unavailable observation or incomplete delivery.

## Design briefs

Use [a single resource](../examples/approval.design.json), [tiered refunds](../examples/checkout.design.json) or [workshop seats](../examples/seats.design.json). Run `python -m mockpier design FILE --out NEW_FOLDER`. Replace FILE with `-` for UTF-8 JSON on stdin. To review an import with explicit overrides, use `python -m mockpier design examples/checkout.openapi.json --brief examples/checkout.design.json --out .mockpier-review`. An OpenAPI import remains REVIEW until you validate the generated fields and use the reviewed contract and cases as input.

The first entry in `flows` is the primary POST path. Further entries describe up to 12 related collections at the same base URL. The default read path is the create path plus `/{id}`. A child `link.field` references the primary ID. Active rows require a parent in one of the optional `link.states`. The sum of positive integer `link.amount` fields per parent in that child collection may not exceed the parent's `link.limit` field. Rows in `link.exclude` states do not consume the limit. Validation is transactional. Each child has separate state, fault, idempotency and delivery data. Pass its alias to `transition` as `resource`.

Supply `tests` as named lists of steps. Use `questions` for unresolved decisions. `design` records the first successful assertion on a dynamically bound response or subsequent stored field after a successful stateful API call. The time includes parsing and smoke checks and excludes writing the brief. Every acceptance scenario needs an observation. Assertions compare nested JSON types strictly, including booleans versus numbers. A dynamic field containing only nulls or empty containers supplies no business evidence. A mismatched assertion or undeclared route fails (exit 1). Unresolved questions, missing business evidence, static routes or import warnings leave a draft (exit 2). Passing cases (exit 0) are included in the ZIP together with replay commands. Inspect all brief data before sharing. A pass covers the assertions supplied and says nothing about omitted requirements. The manual pack command and dashboard exports do not run the design gate.

## Operational limits

MockPier is a single-user local simulator. Rooms are logical isolation, not access control. Keep it on a trusted machine. The local HTTP service has no user login. Use one process per database. Do not forward ports, run on production hosts or store real personal data. The optional SQLite file contains unencrypted test records and the pending delivery queue. Reopen it with the same launch settings.

Limits include 150 rooms, 32 installed services per room, 500 records and 1,000 pending jobs per service, 12 MiB per room, 350 recent activity rows and 100 recent event snapshots per service. Each transaction rewrites a room document. Use small fixtures. The simulator is built for functional tests and is unsuitable for performance benchmarks.
