from fastapi.testclient import TestClient
from main import app

client = TestClient(app)
HEADERS = {"Authorization": "Bearer " + "a" * 64}
ITEMS = {"items": [{"product_id": 1, "quantity": 2}]}


def test_bag_persists_with_authoritative_prices_and_private_ownership():
    response = client.put("/cart", json=ITEMS, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["total_kobo"] == 17000000
    assert client.get("/cart", headers=HEADERS).json()["quantities"] == {"1": 2}
    assert client.get("/cart", headers={"Authorization": "Bearer " + "b" * 64}).json()["items"] == []
    assert client.get("/cart").json()["session_required"]
    assert client.delete("/cart", headers=HEADERS).status_code == 200
    assert client.get("/cart", headers=HEADERS).json()["items"] == []


def test_cart_refuses_invalid_quantities_prices_or_unavailable_stock():
    assert client.put("/cart", json=ITEMS).status_code == 401
    assert client.put("/cart", json={"items": [{"product_id": 1, "quantity": 4}]}, headers=HEADERS).status_code == 409
    assert client.put("/cart", json={"items": [{"product_id": 1, "quantity": 1, "price": 1}]}, headers=HEADERS).status_code == 422
    assert client.put("/cart", json={"items": [{"product_id": 999, "quantity": 1}]}, headers=HEADERS).status_code == 409
    assert client.put("/cart", json={"items": [{"product_id": 1, "quantity": True}]}, headers=HEADERS).status_code == 422


def test_empty_bag_can_be_saved_and_duplicates_are_rejected():
    assert client.put("/cart", json={"items": []}, headers=HEADERS).json()["total_kobo"] == 0
    assert client.put("/cart", json={"items": ITEMS["items"] * 2}, headers=HEADERS).status_code == 422


def test_stale_writes_cannot_resurrect_an_old_bag():
    saved = client.put("/cart", json=ITEMS, headers=HEADERS).json()
    assert client.put("/cart", json={"items": []}, headers=HEADERS).status_code == 409
    updated = client.put("/cart", json={"items": [], "revision": saved["revision"]}, headers=HEADERS)
    assert updated.status_code == 200
    assert client.put("/cart", json={**ITEMS, "revision": saved["revision"]}, headers=HEADERS).status_code == 409
    assert client.get("/cart", headers=HEADERS).json()["items"] == []
