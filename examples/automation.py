"""Use the controller alongside any browser, REST or application test."""
from mockpier.client import Client
from uuid import uuid4


def main():
    sandbox = Client(room="qa-" + uuid4().hex[:8], service="pay")
    try:
        # Point your application's TEST provider at sandbox.base_url.
        print("Test provider:", sandbox.base_url)
        sandbox.command("rule", state="paid", wait=60, delay=1800, copies=3)
        order = {"order_id": "QA-42", "amount": 9900, "currency": "CNY"}
        # Replace the next line with the action that calls your own checkout.
        status, data = sandbox.api("POST", "/orders", order)
        assert status == 201 and data["status"] == "pending"
        sandbox.advance(61)
        assert sandbox.api("GET", "/orders/QA-42")[1]["status"] == "paid"
        assert sandbox.service_data()["client"] == {}
        sandbox.advance(1800)
        snapshot = sandbox.service_data()
        assert snapshot["client"]["QA-42"]["writes"] == 1
        assert snapshot["metrics"]["ignored"] == 2
        print("PASS: three deliveries, one update in the included sample client.")
        # For your own app assert the actual order / credit / inventory here.
    finally:
        sandbox.command("remove", confirm=sandbox.room)


if __name__ == "__main__":
    main()
