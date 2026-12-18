# MockPier

**Ship a working API sandbox with your docs.** Let an integration partner test payments, refunds and missed callbacks on their own machine, before a shared test environment exists.

[**Download ZIP**](https://github.com/hercules583/mockpier/archive/refs/heads/main.zip) · [**中文说明**](README.zh-CN.md) · [Provider guide](#give-a-partner-a-sandbox) · [Automation](#automate-the-hard-parts) · [MIT](LICENSE)

**给服务商**　把接口文档做成可运行的沙箱，发一个 ZIP 就能交付甲方。

**给测试工程师**　自己控制支付、退款、签约和物流状态，模拟重复通知、网络异常和半小时后才到的回调。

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
- **Use an AI client.** `python -m mockpier mcp --room ci --service pay` exposes seven scoped tools over stdio. The dashboard has a copyable configuration under **Connect**.
- **Keep state between restarts.** Launch with `python -m mockpier serve --db lab.sqlite`. By default the session lives in memory.
- **Build your own scenarios.** See [the contract and automation reference](docs/guide.md) and [contributing guide](CONTRIBUTING.md).

[![Check](https://github.com/hercules583/mockpier/actions/workflows/check.yml/badge.svg)](https://github.com/hercules583/mockpier/actions/workflows/check.yml) · Free software under the [MIT license](LICENSE).
