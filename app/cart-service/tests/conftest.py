import hashlib
import json
import sqlite3
import pytest
import main

ORDER_ID = "12345678-1234-4234-8234-123456789012"
TOKEN = "a" * 64

@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PAYMENT_ADMIN_KEY", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    path = tmp_path / "shop.db"
    monkeypatch.setenv("SQLITE_PATH", str(path))
    monkeypatch.setattr(main.database, "initialized", False)
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, price_kobo BIGINT, currency TEXT, stock INTEGER, image_url TEXT);
            INSERT INTO products VALUES (1, 'Headphones', 8500000, 'NGN', 3, '/image.svg');
            INSERT INTO products VALUES (2, 'Keyboard', 6500000, 'NGN', 1, '/image.svg');
            CREATE TABLE checkout_orders (id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, request_hash TEXT, token_hash TEXT, details TEXT);
        """)
        details={"id":ORDER_ID,"reference":"SS-TEST","total_kobo":8500000,"currency":"NGN","payment_status":"due_on_delivery","status":"confirmed"}
        connection.execute("INSERT INTO checkout_orders VALUES (?, ?, ?, ?, ?)",
            (ORDER_ID,"test-key","test-hash",hashlib.sha256(TOKEN.encode()).hexdigest(),json.dumps(details)))
    return path
