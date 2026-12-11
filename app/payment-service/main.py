import json
import os
import secrets
from uuid import UUID, uuid4

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from database import Database, EVENTS_SCHEMA, create_app, now, run, token_hash

SCHEMA = """CREATE TABLE IF NOT EXISTS cash_payments (
    order_id TEXT PRIMARY KEY, amount_kobo BIGINT NOT NULL, collected_at TEXT NOT NULL
)"""
database = Database((SCHEMA, EVENTS_SCHEMA), ("SELECT id FROM checkout_orders LIMIT 1",))
app = create_app("payment-service", database)


class Collection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_kobo: int = Field(strict=True, gt=0)


@app.get("/payments")
def capabilities():
    return {"service": "payment-service", "payment_methods": ["pay_on_delivery"], "online_payments": False}


@app.get("/payments/{order_id}")
def get_payment(order_id: UUID, authorization: str | None = Header(default=None)):
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection() as (connection, postgres):
            cursor = connection.cursor()
            order = database.owned_order(cursor, order_id, owner, postgres)
            database.execute(cursor, "SELECT amount_kobo, collected_at FROM cash_payments WHERE order_id = ?", (str(order_id),), postgres)
            row = cursor.fetchone()
            return {"service": "payment-service", "order_id": str(order_id), "method": "pay_on_delivery", "currency": "NGN",
                    "status": "paid" if row else "due_on_delivery", "amount_kobo": order["total_kobo"],
                    "collected_kobo": row[0] if row else 0, "collected_at": row[1] if row else None}
    return run(action)


@app.post("/payments/{order_id}/collect")
def collect_payment(order_id: UUID, request: Collection, x_api_key: str | None = Header(default=None)):
    key = os.getenv("PAYMENT_ADMIN_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Payment administration is not configured")
    if not x_api_key or not secrets.compare_digest(key, x_api_key):
        raise HTTPException(status_code=401, detail="Invalid payment administration key")
    def action():
        database.initialize()
        with database.connection(write=True) as (connection, postgres):
            cursor = connection.cursor()
            query = "SELECT details FROM checkout_orders WHERE id = ?"
            if postgres:
                query += " FOR UPDATE"
            database.execute(cursor, query, (str(order_id),), postgres)
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Order not found")
            order = json.loads(row[0])
            if request.amount_kobo != order["total_kobo"]:
                raise HTTPException(status_code=409, detail="The collected amount must match the order total")
            database.execute(cursor, "SELECT collected_at FROM cash_payments WHERE order_id = ?", (str(order_id),), postgres)
            previous = cursor.fetchone()
            if previous:
                return {"service": "payment-service", "order_id": str(order_id), "status": "paid", "collected_at": previous[0], "created": False}
            timestamp = now()
            database.execute(cursor, "INSERT INTO cash_payments (order_id, amount_kobo, collected_at) VALUES (?, ?, ?)",
                             (str(order_id), request.amount_kobo, timestamp), postgres)
            order["payment_status"] = "paid"
            database.execute(cursor, "UPDATE checkout_orders SET details = ? WHERE id = ?", (json.dumps(order), str(order_id)), postgres)
            database.execute(cursor, "INSERT INTO order_events (id, order_id, event_type, message, created_at) VALUES (?, ?, ?, ?, ?)",
                             (str(uuid4()), str(order_id), "payment_collected", "Payment received on delivery. Thank you!", timestamp), postgres)
            return {"service": "payment-service", "order_id": str(order_id), "status": "paid", "collected_at": timestamp, "created": True}
    return run(action)
