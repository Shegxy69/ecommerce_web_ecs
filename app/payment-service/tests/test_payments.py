import json
import sqlite3
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)
ORDER_ID = "12345678-1234-4234-8234-123456789012"
URL = f"/payments/{ORDER_ID}"
OWNER = {"Authorization": "Bearer " + "a" * 64}


def test_customer_can_only_see_their_own_payment_status():
    response = client.get(URL, headers=OWNER)
    assert response.status_code == 200
    assert response.json()["status"] == "due_on_delivery"
    assert response.json()["collected_kobo"] == 0
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers={"Authorization": "Bearer " + "b" * 64}).status_code == 404
    assert client.get("/payments").json()["online_payments"] is False


def test_only_admin_can_record_cash_collection_and_retries_are_safe(store, monkeypatch):
    assert client.post(URL + "/collect", json={"amount_kobo": 8500000}).status_code == 503
    monkeypatch.setenv("PAYMENT_ADMIN_KEY", "test-payment-admin")
    assert client.post(URL + "/collect", json={"amount_kobo": 8500000}).status_code == 401
    headers = {"X-API-Key": "test-payment-admin"}
    assert client.post(URL + "/collect", json={"amount_kobo": 1}, headers=headers).status_code == 409
    first = client.post(URL + "/collect", json={"amount_kobo": 8500000}, headers=headers)
    second = client.post(URL + "/collect", json={"amount_kobo": 8500000}, headers=headers)
    assert first.json()["created"] is True
    assert second.json()["created"] is False
    assert client.get(URL, headers=OWNER).json()["status"] == "paid"
    with sqlite3.connect(store) as connection:
        assert connection.execute("SELECT count(*) FROM cash_payments").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM order_events").fetchone()[0] == 1
        assert json.loads(connection.execute("SELECT details FROM checkout_orders").fetchone()[0])["payment_status"] == "paid"
