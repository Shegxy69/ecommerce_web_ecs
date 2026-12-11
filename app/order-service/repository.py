"""Persist checkout and stock changes in one transaction in the existing catalog DB."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
from threading import Lock
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4


SCHEMA = """
CREATE TABLE IF NOT EXISTS checkout_orders (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    request_hash TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    details TEXT NOT NULL
)
"""
EVENTS_SCHEMA = """CREATE TABLE IF NOT EXISTS order_events (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL, event_type TEXT NOT NULL,
    message TEXT NOT NULL, created_at TEXT NOT NULL
)"""
CART_SCHEMA = """CREATE TABLE IF NOT EXISTS guest_carts (
    token_hash TEXT PRIMARY KEY, items TEXT NOT NULL, updated_at TEXT NOT NULL
)"""


class CheckoutConflict(Exception):
    pass


class OrderRepository:
    def __init__(self):
        self.initialized = False
        self.initialization_lock = Lock()

    @contextmanager
    def connection(self, write=False):
        url = os.getenv("DATABASE_URL", "")
        postgres = bool(url)
        if postgres:
            import pg8000.dbapi

            config = urlsplit(url)
            if config.scheme not in ("postgresql", "postgres") or not config.hostname or not config.path.strip("/"):
                raise ValueError("A PostgreSQL database URL is required")
            if parse_qs(config.query).get("sslmode", ["verify-full"])[0] not in ("require", "verify-ca", "verify-full"):
                raise ValueError("Database TLS must be enabled")
            ca_file = os.getenv("DATABASE_SSL_ROOT_CERT", str(Path(__file__).parent / "certs" / "rds-us-east-1-bundle.pem"))
            connection = pg8000.dbapi.connect(
                user=unquote(config.username or "postgres"), password=unquote(config.password or ""),
                host=config.hostname, port=config.port or 5432, database=unquote(config.path.lstrip("/")),
                ssl_context=ssl.create_default_context(cafile=ca_file), timeout=10,
            )
        else:
            if os.getenv("APP_ENV", "local").lower() in ("production", "prod"):
                raise RuntimeError("DATABASE_URL is required in production")
            path = Path(os.getenv("SQLITE_PATH", str(Path.home() / ".shopstack" / "products.db")))
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            connection = sqlite3.connect(str(path), timeout=10)
        try:
            if write and not postgres:
                connection.execute("BEGIN IMMEDIATE")
            yield connection, postgres
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def execute(cursor, query, parameters=(), postgres=False):
        cursor.execute(query.replace("?", "%s") if postgres else query, parameters)

    def initialize(self):
        with self.initialization_lock:
            if self.initialized:
                return
            with self.connection(write=True) as (connection, postgres):
                cursor = connection.cursor()
                if postgres:
                    cursor.execute("SELECT pg_advisory_xact_lock(841105301)")
                cursor.execute(SCHEMA)
                cursor.execute(EVENTS_SCHEMA)
                cursor.execute(CART_SCHEMA)
            self.initialized = True

    def check(self):
        self.initialize()
        self.delivery_fee()
        with self.connection() as (connection, _):
            cursor = connection.cursor()
            cursor.execute("SELECT 1 FROM checkout_orders LIMIT 1")
            cursor.execute("SELECT id, price_kobo, currency, stock FROM products LIMIT 1")

    @staticmethod
    def delivery_fee():
        fee = int(os.getenv("DELIVERY_FEE_KOBO", "0"))
        if not 0 <= fee <= 100000000:
            raise ValueError("Invalid delivery fee")
        return fee

    def build_quote(self, cursor, items, postgres=False, lock=False):
        lines = []
        # Stable lock order prevents deadlocks between bags containing the same products.
        for item in sorted(items, key=lambda value: value["product_id"]):
            query = "SELECT id, name, price_kobo, currency, stock, image_url FROM products WHERE id = ?"
            if lock and postgres:
                query += " FOR UPDATE"
            self.execute(cursor, query, (item["product_id"],), postgres)
            row = cursor.fetchone()
            if row is None:
                raise CheckoutConflict("A product in your bag is no longer available. Please review your bag.")
            product_id, name, price, currency, stock, image = row
            if currency != "NGN" or price <= 0:
                raise CheckoutConflict("A product is not available for checkout.")
            if stock < item["quantity"]:
                raise CheckoutConflict(f"Not enough stock for {name}. Please review your bag.")
            lines.append({"product_id": product_id, "name": name, "quantity": item["quantity"],
                          "unit_price_kobo": price, "line_total_kobo": price * item["quantity"], "image_url": image})
        subtotal = sum(line["line_total_kobo"] for line in lines)
        fee = self.delivery_fee()
        return {"items": lines, "currency": "NGN", "subtotal_kobo": subtotal,
                "delivery_fee_kobo": fee, "total_kobo": subtotal + fee, "payment_method": "pay_on_delivery"}

    def quote(self, items):
        self.initialize()
        with self.connection() as (connection, postgres):
            return self.build_quote(connection.cursor(), items, postgres)

    def checkout(self, request, idempotency_key):
        self.initialize()
        token_hash = hashlib.sha256(request["access_token"].encode()).hexdigest()
        fingerprint = hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with self.connection(write=True) as (connection, postgres):
            cursor = connection.cursor()
            if postgres:
                lock_id = int.from_bytes(hashlib.sha256(idempotency_key.encode()).digest()[:8], "big", signed=True)
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))
            self.execute(cursor, "SELECT request_hash, token_hash, details FROM checkout_orders WHERE idempotency_key = ?", (idempotency_key,), postgres)
            previous = cursor.fetchone()
            if previous:
                if previous[0] != fingerprint or not secrets.compare_digest(previous[1], token_hash):
                    raise CheckoutConflict("This checkout attempt has changed. Please review your bag and start again.")
                return json.loads(previous[2]), False
            quote = self.build_quote(cursor, request["items"], postgres, lock=True)
            if quote["total_kobo"] != request["expected_total_kobo"]:
                raise CheckoutConflict("Prices or delivery fees have changed. Please review the updated total.")
            for line in quote["items"]:
                self.execute(cursor, "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                             (line["quantity"], line["product_id"], line["quantity"]), postgres)
                if cursor.rowcount != 1:
                    raise CheckoutConflict("Stock has changed. Please review your bag.")
            order_id = str(uuid4())
            order = {**quote, "id": order_id, "reference": "SS-" + order_id.replace("-", "").upper(),
                     "status": "confirmed", "payment_status": "due_on_delivery", "customer": request["customer"],
                     "created_at": datetime.now(timezone.utc).isoformat()}
            self.execute(cursor, "INSERT INTO checkout_orders (id, idempotency_key, request_hash, token_hash, details) VALUES (?, ?, ?, ?, ?)",
                         (order_id, idempotency_key, fingerprint, token_hash, json.dumps(order)), postgres)
            for event_type, message in (("order_confirmed", "Your order is confirmed."),
                                        ("payment_due", "Payment is due when your order arrives.")):
                self.execute(cursor, "INSERT INTO order_events (id, order_id, event_type, message, created_at) VALUES (?, ?, ?, ?, ?)",
                             (str(uuid4()), order_id, event_type, message, order["created_at"]), postgres)
            if request.get("cart_token"):
                cart_hash = hashlib.sha256(request["cart_token"].encode()).hexdigest()
                cart_query = "SELECT items FROM guest_carts WHERE token_hash = ?"
                if postgres:
                    cart_query += " FOR UPDATE"
                self.execute(cursor, cart_query, (cart_hash,), postgres)
                cart = cursor.fetchone()
                if cart:
                    purchased = {item["product_id"]: item["quantity"] for item in quote["items"]}
                    remaining = [{"product_id": item["product_id"], "quantity": item["quantity"] - purchased.get(item["product_id"], 0)}
                                 for item in json.loads(cart[0]) if item["quantity"] > purchased.get(item["product_id"], 0)]
                    self.execute(cursor, "UPDATE guest_carts SET items = ?, updated_at = ? WHERE token_hash = ?",
                                 (json.dumps(remaining), order["created_at"], cart_hash), postgres)
                else:
                    self.execute(cursor, "INSERT INTO guest_carts (token_hash, items, updated_at) VALUES (?, ?, ?) ON CONFLICT (token_hash) DO NOTHING",
                                 (cart_hash, "[]", order["created_at"]), postgres)
            return order, True

    def get_order(self, order_id, token):
        self.initialize()
        with self.connection() as (connection, postgres):
            cursor = connection.cursor()
            self.execute(cursor, "SELECT token_hash, details FROM checkout_orders WHERE id = ?", (order_id,), postgres)
            row = cursor.fetchone()
            if row is None or not secrets.compare_digest(row[0], hashlib.sha256(token.encode()).hexdigest()):
                return None
            return json.loads(row[1])
