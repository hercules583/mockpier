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

OpenAPI 3 JSON and Swagger 2 JSON use a subset of body schemas, first numeric 2xx responses and local references. The importer creates synthetic field values and promotes the first POST collection plus GET-by-ID pair to a state machine. Remaining routes use static responses. `--static` disables promotion. No live provider calls are made.

Markdown and plain text may contain a fenced JSON block or lines such as `POST /invoices`. Optional CLI support for YAML and text-based PDFs uses `python -m pip install ".[importers]"`. Only endpoint patterns and fenced JSON are recognized in document text. No image OCR, general language model, nested security schemes, multipart, streaming, remote references or automatic inference of business rules. Large definitions should be split by domain.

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
- Clients may set `Idempotency-Key` for mutations. The first successful response for that key is cached per room and service. A different request under the same key returns 409. Capacity is 500 keys. Use unique IDs.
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

For an MCP client with stdio support, set its working directory to the project root or install the local project first. Start the HTTP service separately. Adjust the port and room in your client configuration.

```json
{
  "mcpServers": {
    "mockpier": {
      "command": "python",
      "args": ["-m", "mockpier", "mcp", "--room", "ci", "--service", "pay"]
    }
  }
}
```

Tools are `inspect`, `seed`, `transition`, `advance`, `fault`, `rule` and `check`. They cannot change the configured destination. Use synthetic data because tool results can include sample data and record fields.

## Operational limits

MockPier is a single-user local simulator. Rooms are logical isolation, not access control. Keep it on a trusted machine. The local HTTP service has no user login. Use one process per database. Do not forward ports, run on production hosts or store real personal data. The optional SQLite file contains unencrypted test records and the pending delivery queue. Reopen it with the same launch settings.

Limits include 150 rooms, 32 installed services per room, 500 records and 1,000 pending jobs per service, 12 MiB per room, 350 recent activity rows and 100 recent event snapshots per service. Each transaction rewrites a room document. Use small fixtures. The simulator is built for functional tests and is unsuitable for performance benchmarks.
