import json

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from database import Database, create_app, now, run, token_hash

SCHEMA = """CREATE TABLE IF NOT EXISTS guest_carts (
    token_hash TEXT PRIMARY KEY, items TEXT NOT NULL, updated_at TEXT NOT NULL
)"""
database = Database((SCHEMA,), ("SELECT id, price_kobo, stock FROM products LIMIT 1",))
app = create_app("cart-service", database)


class CartItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int = Field(strict=True, gt=0)
    quantity: int = Field(strict=True, ge=1, le=99)


class CartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CartItem] = Field(max_length=30)
    revision: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def unique_items(self):
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Each product may appear only once")
        return self


def render_cart(cursor, items, postgres, strict=False):
    lines = []
    for item in items:
        database.execute(cursor, "SELECT id, name, price_kobo, currency, stock, image_url FROM products WHERE id = ?", (item["product_id"],), postgres)
        row = cursor.fetchone()
        if row is None or row[3] != "NGN" or row[4] <= 0:
            if strict:
                raise HTTPException(status_code=409, detail="A product in your bag is no longer available. Refresh the collection.")
            continue
        product_id, name, price, currency, stock, image = row
        if strict and stock < item["quantity"]:
            raise HTTPException(status_code=409, detail=f"Only {stock} available for {name}. Refresh the collection.")
        quantity = min(item["quantity"], stock, 99)
        lines.append({"product_id": product_id, "name": name, "quantity": quantity, "unit_price_kobo": price,
                      "line_total_kobo": quantity * price, "currency": currency, "image_url": image})
    return {"service": "cart-service", "items": lines, "quantities": {str(item["product_id"]): item["quantity"] for item in lines},
            "total_kobo": sum(item["line_total_kobo"] for item in lines), "currency": "NGN"}


@app.get("/cart")
def get_cart(authorization: str | None = Header(default=None)):
    if authorization is None:
        return {"service": "cart-service", "items": [], "currency": "NGN", "session_required": True}
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection() as (connection, postgres):
            cursor = connection.cursor()
            database.execute(cursor, "SELECT items, updated_at FROM guest_carts WHERE token_hash = ?", (owner,), postgres)
            row = cursor.fetchone()
            return {**render_cart(cursor, json.loads(row[0]) if row else [], postgres), "revision": row[1] if row else None}
    return run(action)


@app.put("/cart")
@app.post("/cart")
def save_cart(request: CartInput, authorization: str | None = Header(default=None)):
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection(write=True) as (connection, postgres):
            cursor = connection.cursor()
            if postgres:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", (int(owner[:16], 16) - 2**63,))
            query = "SELECT updated_at FROM guest_carts WHERE token_hash = ?"
            if postgres:
                query += " FOR UPDATE"
            database.execute(cursor, query, (owner,), postgres)
            existing = cursor.fetchone()
            if request.revision != (existing[0] if existing else None):
                raise HTTPException(status_code=409, detail="Your saved bag changed. Please review the latest bag.")
            items = [item.model_dump() for item in request.items]
            result = render_cart(cursor, items, postgres, strict=True)
            revision = now()
            database.execute(cursor, """INSERT INTO guest_carts (token_hash, items, updated_at) VALUES (?, ?, ?)
                ON CONFLICT (token_hash) DO UPDATE SET items = excluded.items, updated_at = excluded.updated_at""",
                (owner, json.dumps(items), revision), postgres)
            return {**result, "revision": revision}
    return run(action)


@app.delete("/cart")
def clear_cart(authorization: str | None = Header(default=None)):
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection(write=True) as (connection, postgres):
            database.execute(connection.cursor(), "DELETE FROM guest_carts WHERE token_hash = ?", (owner,), postgres)
        return {"service": "cart-service", "cleared": True}
    return run(action)
