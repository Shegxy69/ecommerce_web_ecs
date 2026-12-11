"""Run the complete guest shopping flow against isolated local data, without AWS."""
import importlib.util
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("product-service", "user-service", "cart-service", "order-service", "payment-service", "notification-service")


def load_service(service):
    for dependency in ("repository", "database", "catalog"):
        sys.modules.pop(dependency, None)
    directory = ROOT / "app" / service
    sys.path.insert(0, str(directory))
    name = "shopping_check_" + service.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, directory / "main.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    sys.path.remove(str(directory))
    return TestClient(module.app)


def check():
    helpers = [ROOT / "app" / service / "database.py" for service in ("user-service", "cart-service", "payment-service", "notification-service")]
    assert len({helper.read_bytes() for helper in helpers}) == 1, "Database helper copies have drifted"
    clients = {service: load_service(service) for service in SERVICES}
    products, users, carts, orders, payments, notifications = (clients[service] for service in SERVICES)
    catalog = products.get("/products").json()["items"]
    assert len(catalog) == 20
    guest = "a" * 64
    receipt_token = "b" * 64
    guest_headers = {"Authorization": "Bearer " + guest}
    receipt_headers = {"Authorization": "Bearer " + receipt_token}
    customer = {"name": "Test Customer", "email": "customer@example.test", "phone": "+2348000000000",
                "address": "10 Test Street", "city": "Ikeja", "state": "Lagos", "country": "Nigeria"}
    assert users.put("/users/me", json=customer, headers=guest_headers).status_code == 200
    assert users.get("/users/me", headers=guest_headers).json()["customer"] == customer
    items = [{"product_id": product["id"], "quantity": 1} for product in catalog[:2]]
    bag = carts.put("/cart", json={"items": items}, headers=guest_headers)
    assert bag.status_code == 200, bag.text
    quote = orders.post("/orders/quote", json={"items": items})
    assert quote.status_code == 200, quote.text
    request = {"items": items, "customer": customer, "expected_total_kobo": quote.json()["total_kobo"],
               "payment_method": "pay_on_delivery", "access_token": receipt_token, "cart_token": guest}
    key = {"Idempotency-Key": str(uuid4())}
    response = orders.post("/orders/checkout", json=request, headers=key)
    assert response.status_code == 201, response.text
    order = response.json()["order"]
    retry = orders.post("/orders/checkout", json=request, headers=key)
    assert retry.status_code == 200 and retry.json()["order"]["id"] == order["id"]
    assert carts.get("/cart", headers=guest_headers).json()["items"] == []
    assert carts.put("/cart", json={"items": items, "revision": bag.json()["revision"]}, headers=guest_headers).status_code == 409
    for product in catalog[:2]:
        assert products.get(f'/products/{product["id"]}').json()["stock"] == product["stock"] - 1
    order_url = f'/orders/{order["id"]}'
    assert orders.get(order_url).status_code == 401
    assert orders.get(order_url, headers=guest_headers).status_code == 404
    updates_url = f'/notifications?order_id={order["id"]}'
    events = notifications.get(updates_url, headers=receipt_headers)
    assert events.status_code == 200, events.text
    assert [event["type"] for event in events.json()["items"]] == ["order_confirmed", "payment_due"]
    payment_url = f'/payments/{order["id"]}'
    assert payments.get(payment_url, headers=receipt_headers).json()["status"] == "due_on_delivery"
    assert payments.post(payment_url + "/collect", json={"amount_kobo": order["total_kobo"]}).status_code == 401
    collection_headers = {"X-API-Key": os.environ["PAYMENT_ADMIN_KEY"]}
    collected = payments.post(payment_url + "/collect", json={"amount_kobo": order["total_kobo"]}, headers=collection_headers)
    assert collected.status_code == 200 and collected.json()["created"] is True
    assert payments.post(payment_url + "/collect", json={"amount_kobo": order["total_kobo"]}, headers=collection_headers).json()["created"] is False
    assert payments.get(payment_url, headers=receipt_headers).json()["status"] == "paid"
    assert orders.get(order_url, headers=receipt_headers).json()["order"]["payment_status"] == "paid"
    assert notifications.get(updates_url, headers=receipt_headers).json()["items"][-1]["type"] == "payment_collected"
    assert users.delete("/users/me", headers=guest_headers).status_code == 200
    assert users.get("/users/me", headers=guest_headers).status_code == 404
    for service, client in clients.items():
        assert client.get("/health").status_code == 200, service
        ready = client.get("/ready")
        assert ready.status_code == 200, (service, ready.text)
    print("PASS: all six services, saved profile/bag, checkout, stock, safe retries, private receipt, cash collection, and timeline")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="shopstack-shopping-check-") as directory:
        os.environ.pop("DATABASE_URL", None)
        os.environ["APP_ENV"] = "test"
        os.environ["SQLITE_PATH"] = str(Path(directory) / "catalog.db")
        os.environ["DELIVERY_FEE_KOBO"] = "250000"
        os.environ["PAYMENT_ADMIN_KEY"] = "local-integration-test-key"
        check()
