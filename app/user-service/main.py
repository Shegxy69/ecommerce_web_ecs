from uuid import uuid4
import json

from fastapi import Header, HTTPException
from database import Database, DeliveryProfile, create_app, now, run, token_hash

SCHEMA = """CREATE TABLE IF NOT EXISTS customer_profiles (
    id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, details TEXT NOT NULL, updated_at TEXT NOT NULL
)"""
database = Database((SCHEMA,))
app = create_app("user-service", database)


@app.get("/users")
def capabilities():
    return {"service": "user-service", "features": ["private_delivery_profiles", "guest_checkout"]}


@app.get("/users/me")
def get_profile(authorization: str | None = Header(default=None)):
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection() as (connection, postgres):
            cursor = connection.cursor()
            database.execute(cursor, "SELECT id, details FROM customer_profiles WHERE token_hash = ?", (owner,), postgres)
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="No saved delivery details")
            return {"service": "user-service", "id": row[0], "customer": json.loads(row[1])}
    return run(action)


@app.put("/users/me")
def save_profile(profile: DeliveryProfile, authorization: str | None = Header(default=None)):
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection(write=True) as (connection, postgres):
            cursor = connection.cursor()
            database.execute(cursor, """INSERT INTO customer_profiles (id, token_hash, details, updated_at)
                VALUES (?, ?, ?, ?) ON CONFLICT (token_hash) DO UPDATE SET details = excluded.details, updated_at = excluded.updated_at
                RETURNING id""", (str(uuid4()), owner, json.dumps(profile.model_dump()), now()), postgres)
            return {"service": "user-service", "id": cursor.fetchone()[0], "customer": profile.model_dump()}
    return run(action)


@app.delete("/users/me")
def delete_profile(authorization: str | None = Header(default=None)):
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection(write=True) as (connection, postgres):
            database.execute(connection.cursor(), "DELETE FROM customer_profiles WHERE token_hash = ?", (owner,), postgres)
        return {"service": "user-service", "deleted": True}
    return run(action)
