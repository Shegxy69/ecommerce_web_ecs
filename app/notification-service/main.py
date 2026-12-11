from uuid import UUID

from fastapi import Header
from database import Database, EVENTS_SCHEMA, create_app, run, token_hash

database = Database((EVENTS_SCHEMA,), ("SELECT id FROM checkout_orders LIMIT 1",))
app = create_app("notification-service", database)


@app.get("/notifications")
def order_notifications(order_id: UUID | None = None, authorization: str | None = Header(default=None)):
    if order_id is None:
        return {"service": "notification-service", "channels": ["in_app"], "email_enabled": False, "items": []}
    owner = token_hash(authorization)
    def action():
        database.initialize()
        with database.connection() as (connection, postgres):
            cursor = connection.cursor()
            database.owned_order(cursor, order_id, owner, postgres)
            database.execute(cursor, "SELECT id, event_type, message, created_at FROM order_events WHERE order_id = ? ORDER BY created_at, CASE event_type WHEN 'order_confirmed' THEN 0 WHEN 'payment_due' THEN 1 ELSE 2 END, id",
                             (str(order_id),), postgres)
            return {"service": "notification-service", "order_id": str(order_id), "items": [
                {"id": row[0], "type": row[1], "message": row[2], "created_at": row[3]} for row in cursor.fetchall()]}
    return run(action)
