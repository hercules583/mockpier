# MockPier

**Turn a business rule into a local API your tests can call.** Model related records, deliver callbacks, reject invalid requests and hand the same running example to a partner. Python 3.10+, standard library only for the core.

[中文入门](README.zh-CN.md) · [Agent workflow](skills/mockpier/SKILL.md) · [Persistent host](docs/guide.md#persistent-host) · [Test evidence](docs/validation.md) · [Roadmap](ROADMAP.md) · [MIT](LICENSE)

## Give your coding agent the repository and one request

> Use https://github.com/hercules583/mockpier and read AGENTS.md. Make a six-seat workshop API. Reject bookings before opening. Reserve four, reject three more, cancel the first group and then allow all six. Retries must not consume extra seats. Run the tests, show a failing counterexample and give me a replayable kit.

Your agent translates the request into a short JSON brief. MockPier executes it offline. Try a complete [example](examples/seats.design.json) in the checkout without installing a client, starting a server or writing fixtures.

```sh
python -m mockpier design examples/seats.design.json --out .mockpier-seats
```

Look in the new directory for `report.json`, a service definition, test cases and Postman requests. On **PASS**, unzip `seats.zip` and replay the included `cases/01.json` with `python -m mockpier check --local --case cases/01.json`. **REVIEW** retains a draft when only status codes, static responses, imported placeholders or unresolved questions remain. **FAIL** identifies a broken assertion. The automated design command only packages passing scenarios. The general-purpose `pack` command and dashboard exports are manual.

| What you need | Run from the checkout |
| --- | --- |
| A one-shot sandbox | `python -m mockpier check --local --case examples/late-payment.json` |
| A stable test URL that survives the agent | `python -m mockpier host --templates .mockpier-seats/templates --data .mockpier-seats/state` in its own process. Use `http://127.0.0.1:7319/s/demo/seats` |
| Add to a running persistent host | Append `--install --room demo` when designing. An identical definition is reused. Conflicts leave the original untouched. |
| Stdio configuration with absolute paths | `python -m mockpier mcp --print-config` starts a private simulator when the client connects. Add `--port 7319 --service seats` to attach to the existing host. |
| A counterexample with three HTTP 204 responses | `python -m mockpier demo` compares two synthetic merchants. [Verify your test receiver](docs/guide.md#verify-a-business-counter) separately. |

Use a new output directory for each design. Review any data in the contract and acceptance cases before sending the ZIP. A sandbox pass covers only the specified cases. No external application is verified by `design` or `check`.

## Start with one request and response

Give your agent a [sanitized POST exchange](examples/print.sample.json) and the outcome you need.

> Model these print jobs by job_id. Require positive copies and a boolean color flag. Reject duplicate jobs without overwriting the original. Allow a queued job to be cancelled once. Run acceptance, list assumptions and give me a replay kit.

The agent can pipe [rules and independent tests](examples/print.rules.json) through `--brief -` without rewriting the sample or its response mapping. Try the supplied files together.

```sh
python -m mockpier design examples/print.sample.json --brief examples/print.rules.json --out .mockpier-print
```

- **Sample only** — omit `--brief examples/print.rules.json` for a runnable draft. MockPier writes and reads two synthetic records. Those checks get their own `sample-probe.json` and leave the verdict at `REVIEW` (exit 2). In the dashboard choose **Partner kits → Try a print job sample → Generate draft** to preview the mapping.
- **Persistent URL** — keep `python -m mockpier host` running separately. Append `--install --room print-ci` to the design command with a fresh output directory. After acceptance, the workspace Postman collection points to `http://127.0.0.1:7319/s/print-ci/press`.
- **See it fail on purpose** — run `python examples/measure_print.py`. An independent HTTP client checks the original order, a broken rule, a same-port restart and a replay from an extracted ZIP. The script cleans up its local host and data.

The single-exchange importer handles one successful POST with a flat scalar request, a string identifier and a JSON object response that may contain nested objects. Confirm the lookup path, required fields and cancellation rules independently. [Input guide](docs/guide.md#start-with-one-post-exchange) · [Test evidence](docs/validation.md#print-jobs)

## When the provider assigns the ID

Give your agent a redacted [HAR](examples/transfers/transfer.har) or a [Postman collection with saved responses](examples/transfers/transfer.postman_collection.json). Include the creation and the subsequent lookup.

> Model library transfers. Require a positive quantity. Retrying the same request must return the original ID. Reject a changed quantity on retry. Create two transfers, dispatch only the first and reject a second dispatch. Read back both destinations, quantities and states.

MockPier takes `receipt.transferId` from the new receipt, builds the lookup path and maps `to_branch` to `data.destination`. Your agent supplies the [business rules and independent expectations](examples/transfers/rules.json). Try the example in a new output directory.

```sh
python -m mockpier design examples/transfers/transfer.har --brief examples/transfers/rules.json --out .mockpier-books
```

- **Temporary run** executes ten steps and includes them in `books.zip` on success. Omit the brief for a draft. A status check alone cannot confirm renamed fields. Test them with distinct new values.
- **Persistent endpoint** keeps a separate `python -m mockpier host` running. Add `--install --room branch-west` to the design command. Use `http://127.0.0.1:7319/s/branch-west/books` from your client or run the exported Postman requests in order.
- **Test recovery and a broken rule** with `python examples/measure_transfers.py`. This script starts and removes its own local host. Select entries by number for longer exports. [Import and capture guide](docs/guide.md#recorded-creation-and-lookup) · [Test evidence](docs/validation.md#library-transfers)

## Explore the dashboard

![MockPier running the payment sandbox on a local port. The dashboard includes live API routes and an interactive duplicate notification example.](docs/console.jpg)

## Try it in a minute

1. [Download and extract the ZIP](https://github.com/hercules583/mockpier/archive/refs/heads/main.zip). You need **Python 3.10+**. The core uses only the standard library.
2. In `mockpier-main` double-click `start.cmd` on Windows, or run `python3 start.py` on macOS or Linux. Leave the terminal open. The console opens at [127.0.0.1:7319](http://127.0.0.1:7319).
3. Click **Run example**. MockPier creates an order and delivers one event three times. The built-in client writes once and ignores the two duplicates.
4. Open **Scenarios → Out of order → Run**. Refund an order before its payment notice arrives. Select **Fast-forward** and advance 1,800 seconds. Check that the example client stays refunded.

Your own application must be configured to use the sandbox URL. The simulator runs on loopback. It never proxies unknown requests to a payment provider. Use fictional data and disposable test keys.

### Turn a manual test into a regression

After a state change, click **Extract & replay regression**. MockPier replaces the original input with the contract sample and immediately runs the state changes, delays and notification counts in a fresh room. Download the JSON and send it to the other team. They can run `python -m mockpier check --case pay-case.json --junit report.xml` against the same contract. This is a minimized state test, so operator timing, HTTP faults, manual resends and external customer data stay out.

## Give a partner a sandbox

Open **Partner kits**. Start from a built-in service, upload [the invoice OpenAPI example](examples/partner.json), or paste two lines.

```text
POST /invoices
GET /invoices/{id}
```

Choose **Generate draft**. Review the ID, fields, states, response and webhook mapping. Select **Add as new service → Self-test → Download runnable ZIP**. Hand that ZIP to the integration team. It includes the selected contract, a local server, the dashboard, a Postman collection, launchers and a SHA-256 checksum. Runtime orders, logs and environment variables stay behind. Review anything you put in the contract itself.

| Service | Create | Try this |
| --- | --- | --- |
| Payments | `POST /orders` | Pay, refund and deliver an old payment event |
| E-signature | `POST /contracts` | Send, decline or expire an agreement |
| Shipping | `POST /parcels` | Move a parcel from transit to an exception and back |
| Document OCR | `POST /jobs` | Complete a job with a synthetic result, or fail and retry |

Compare the [invoice API description](examples/partner.json) with a [reviewed invoice and reversal workflow](examples/invoice/invoice.json). The importer creates an editable draft. It cannot infer a provider's actual rules, credentials, signing protocol or complete schemas. The built-ins use example protocols. Confirm compatibility against the provider before going live.

## Automate the hard parts

With MockPier running, use the SDK from the checkout. Each room has a separate clock, records, queues and failure rules. Point your application at `c.base_url`.

```python
from mockpier.client import Client

c = Client(room="checkout-42", service="pay")
status, order = c.api("POST", "/orders", {
    "order_id": "order-42", "amount": 5900, "currency": "CNY"
})
assert status == 201
c.transition("order-42", "paid", delay=1800, copies=3)
c.advance(1801)
assert c.service_data()["client"]["order-42"]["writes"] == 1
```

For a second run choose a fresh room, or run the [repeatable SDK example](examples/automation.py). The CLI checks run in disposable rooms. They report failures with a nonzero exit code.

```sh
python -m examples.automation
python -m mockpier check --junit checks.xml
python -m mockpier check --case examples/late-payment.json --json evidence.json
```

- **Test your own client.** [Connect a local HTTP receiver](docs/guide.md#signed-test-webhooks) and verify the resulting state in your own system. HTTP 2xx alone cannot prove a business update.
- **Prepare data.** Use **Fixtures** or `c.seed("paid", 10)`. These create sandbox records only.
- **Use an AI client.** `python -m mockpier mcp --room ci --service pay` exposes nine tools through stdio in a temporary sandbox. Add an explicit port to attach to a running host. The dashboard has a copyable configuration under **Connect**.
- **Keep state between restarts.** Launch with `python -m mockpier serve --db lab.sqlite`. By default the session lives in memory.
- **Build your own scenarios.** See [the contract and automation reference](docs/guide.md) and [contributing guide](CONTRIBUTING.md).

[![Check](https://github.com/hercules583/mockpier/actions/workflows/check.yml/badge.svg)](https://github.com/hercules583/mockpier/actions/workflows/check.yml) · Free software under the [MIT license](LICENSE).
