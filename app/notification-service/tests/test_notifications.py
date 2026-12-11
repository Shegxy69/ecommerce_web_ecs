import sqlite3
from fastapi.testclient import TestClient
import main

client = TestClient(main.app)
ORDER_ID = "12345678-1234-4234-8234-123456789012"
OWNER = {"Authorization": "Bearer " + "a" * 64}


def test_order_timeline_is_private_persistent_and_ordered(store):
    main.database.initialize()
    with sqlite3.connect(store) as connection:
        for identifier, kind, message in (("b", "order_confirmed", "Your order is confirmed."), ("a", "payment_due", "Pay on delivery.")):
            connection.execute("INSERT INTO order_events VALUES (?, ?, ?, ?, ?)", (identifier, ORDER_ID, kind, message, "2026-12-11T12:00:00+00:00"))
    url = f"/notifications?order_id={ORDER_ID}"
    response = client.get(url, headers=OWNER)
    assert response.status_code == 200
    assert [item["type"] for item in response.json()["items"]] == ["order_confirmed", "payment_due"]
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer " + "b" * 64}).status_code == 404
    assert client.get("/notifications").json()["email_enabled"] is False
    assert response.headers["cache-control"] == "no-store"
