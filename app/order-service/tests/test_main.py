from fastapi.testclient import TestClient
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import hashlib
import json
from uuid import uuid4

import pytest
import main
from main import app
from repository import OrderRepository

client = TestClient(app)

@pytest.fixture(autouse=True)
def catalog(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "catalog.db"))
    monkeypatch.setenv("DELIVERY_FEE_KOBO", "250000")
    monkeypatch.setattr(main, "repository", OrderRepository())
    with sqlite3.connect(tmp_path / "catalog.db") as connection:
        connection.executescript("""
            CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, price_kobo BIGINT, currency TEXT, stock INTEGER, image_url TEXT);
            INSERT INTO products VALUES (1, 'Headphones', 8500000, 'NGN', 3, '/products/images/wireless-headphones.svg');
            INSERT INTO products VALUES (2, 'Keyboard', 6500000, 'NGN', 1, '/products/images/mechanical-keyboard.svg');
        """)
    return tmp_path / "catalog.db"


def payload():
    return {
        "items": [{"product_id": 1, "quantity": 2}],
        "customer": {"name": "Test Customer", "email": "customer@example.test", "phone": "+2348000000000",
                     "address": "10 Test Street", "city": "Ikeja", "state": "Lagos"},
        "payment_method": "pay_on_delivery", "expected_total_kobo": 17250000, "access_token": "a" * 64,
    }


def place(body=None, key=None):
    return client.post("/orders/checkout", json=body or payload(), headers={"Idempotency-Key": key or str(uuid4())})


def stock(path, product_id=1):
    with sqlite3.connect(path) as connection:
        return connection.execute("SELECT stock FROM products WHERE id = ?", (product_id,)).fetchone()[0]

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_ready():
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["ready"] is True


def test_quote_uses_database_prices_and_delivery_fee():
    response = client.post("/orders/quote", json={"items": payload()["items"]})
    assert response.status_code == 200
    assert response.json()["subtotal_kobo"] == 17000000
    assert response.json()["delivery_fee_kobo"] == 250000
    assert response.json()["total_kobo"] == 17250000
    assert response.headers["cache-control"] == "no-store"


def test_order_survives_restart_and_inventory_decreases(catalog, monkeypatch):
    response = place()
    assert response.status_code == 201
    order = response.json()["order"]
    assert order["status"] == "confirmed"
    assert order["payment_status"] == "due_on_delivery"
    assert order["payment_method"] == "pay_on_delivery"
    assert order["total_kobo"] == 17250000
    assert order["customer"]["country"] == "Nigeria"
    assert stock(catalog) == 1
    monkeypatch.setattr(main, "repository", OrderRepository())
    receipt = client.get(f'/orders/{order["id"]}', headers={"Authorization": "Bearer " + "a" * 64})
    assert receipt.json()["order"] == order
    assert "access_token" not in str(response.json())
    with sqlite3.connect(catalog) as connection:
        assert "a" * 64 not in str(connection.execute("SELECT * FROM checkout_orders").fetchall())


def test_retry_does_not_duplicate_orders_or_stock_deductions(catalog):
    key = str(uuid4())
    first = place(key=key)
    retry = place(key=key)
    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.json()["created"] is False
    assert retry.json()["order"] == first.json()["order"]
    assert stock(catalog) == 1


def test_same_key_cannot_be_reused_for_changed_request(catalog):
    key = str(uuid4())
    assert place(key=key).status_code == 201
    assert place({**payload(), "access_token": "b" * 64}, key).status_code == 409
    assert stock(catalog) == 1


def test_order_details_are_private():
    order = place().json()["order"]
    url = f'/orders/{order["id"]}'
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer " + "b" * 64}).status_code == 404
    assert "customer" not in client.get("/orders").text


@pytest.mark.parametrize("changes", [
    {"items": []}, {"items": [{"product_id": 1, "quantity": 0}]},
    {"items": [{"product_id": 1, "quantity": 1.5}]}, {"items": [{"product_id": 1, "quantity": True}]},
    {"items": [{"product_id": 1, "quantity": 1}, {"product_id": 1, "quantity": 1}]},
    {"customer": {"name": "Test"}}, {"payment_method": "online"}, {"expected_total_kobo": 0},
    {"access_token": "short"}, {"status": "paid"},
])
def test_invalid_checkout_is_rejected(changes, catalog):
    assert place({**payload(), **changes}).status_code == 422
    assert stock(catalog) == 3


def test_missing_idempotency_key_is_rejected():
    assert client.post("/orders/checkout", json=payload()).status_code == 422


def test_changed_prices_do_not_create_orders_or_reduce_stock(catalog):
    with sqlite3.connect(catalog) as connection:
        connection.execute("UPDATE products SET price_kobo = price_kobo + 100 WHERE id = 1")
    assert place().status_code == 409
    assert stock(catalog) == 3
    with sqlite3.connect(catalog) as connection:
        assert connection.execute("SELECT count(*) FROM checkout_orders").fetchone()[0] == 0


def test_out_of_stock_and_missing_products_leave_inventory_unchanged(catalog):
    assert place({**payload(), "items": [{"product_id": 1, "quantity": 4}]}).status_code == 409
    assert place({**payload(), "items": [{"product_id": 999, "quantity": 1}]}).status_code == 409
    assert stock(catalog) == 3


def test_failed_insert_rolls_back_stock_changes(catalog):
    main.repository.initialize()
    with sqlite3.connect(catalog) as connection:
        connection.execute("CREATE TRIGGER reject_order BEFORE INSERT ON checkout_orders BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    assert place().status_code == 503
    assert stock(catalog) == 3


def test_concurrent_orders_do_not_oversell(catalog):
    main.repository.initialize()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: place(), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert stock(catalog) == 1


def test_concurrent_identical_requests_create_one_order(catalog):
    main.repository.initialize()
    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: place(key=key), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json()["order"]["id"] == responses[1].json()["order"]["id"]
    assert stock(catalog) == 1


def test_production_requires_database_but_health_stays_available(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with TestClient(app) as running:
        assert running.get("/health").status_code == 200
        assert running.get("/ready").status_code == 503
        assert running.post("/orders/quote", json={"items": payload()["items"]}).status_code == 503


def test_checkout_updates_saved_bag_and_saves_timeline_atomically(catalog):
    main.repository.initialize()
    cart_token = "c" * 64
    owner = hashlib.sha256(cart_token.encode()).hexdigest()
    with sqlite3.connect(catalog) as connection:
        connection.execute("INSERT INTO guest_carts VALUES (?, ?, ?)", (owner, json.dumps([
            {"product_id": 1, "quantity": 3}, {"product_id": 2, "quantity": 1}]), "now"))
    response = place({**payload(), "cart_token": cart_token})
    assert response.status_code == 201
    with sqlite3.connect(catalog) as connection:
        assert json.loads(connection.execute("SELECT items FROM guest_carts").fetchone()[0]) == [
            {"product_id": 1, "quantity": 1}, {"product_id": 2, "quantity": 1}]
        assert {row[0] for row in connection.execute("SELECT event_type FROM order_events")} == {"order_confirmed", "payment_due"}
