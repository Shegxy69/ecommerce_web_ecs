"""Standalone database helpers for the independently built ECS services."""
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import ssl
from threading import Lock
import time
from urllib.parse import parse_qs, unquote, urlsplit

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Literal

EVENTS_SCHEMA = """CREATE TABLE IF NOT EXISTS order_events (
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL, event_type TEXT NOT NULL,
    message TEXT NOT NULL, created_at TEXT NOT NULL
)"""


def now():
    return datetime.now(timezone.utc).isoformat()


def token_hash(authorization):
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise HTTPException(status_code=401, detail="A private session token is required")
    return hashlib.sha256(token.encode()).hexdigest()


class Database:
    def __init__(self, schemas=(), checks=()):
        self.schemas, self.checks = schemas, checks
        self.initialized = False
        self.lock = Lock()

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
            ca = os.getenv("DATABASE_SSL_ROOT_CERT", str(Path(__file__).parent / "certs" / "rds-us-east-1-bundle.pem"))
            connection = pg8000.dbapi.connect(user=unquote(config.username or "postgres"), password=unquote(config.password or ""),
                host=config.hostname, port=config.port or 5432, database=unquote(config.path.lstrip("/")),
                ssl_context=ssl.create_default_context(cafile=ca), timeout=10)
        else:
            if os.getenv("APP_ENV", "local").lower() in ("prod", "production"):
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
        with self.lock:
            if self.initialized:
                return
            with self.connection(write=True) as (connection, postgres):
                cursor = connection.cursor()
                if postgres:
                    cursor.execute("SELECT pg_advisory_xact_lock(841105301)")
                for schema in self.schemas:
                    cursor.execute(schema)
            self.initialized = True

    def check(self):
        self.initialize()
        with self.connection() as (connection, _):
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            for query in self.checks:
                cursor.execute(query)

    def owned_order(self, cursor, order_id, owner_hash, postgres=False, lock=False):
        query = "SELECT token_hash, details FROM checkout_orders WHERE id = ?"
        if lock and postgres:
            query += " FOR UPDATE"
        self.execute(cursor, query, (str(order_id),), postgres)
        row = cursor.fetchone()
        if row is None or not secrets.compare_digest(row[0], owner_hash):
            raise HTTPException(status_code=404, detail="Order not found")
        return json.loads(row[1])


def run(action):
    try:
        return action()
    except HTTPException:
        raise
    except Exception:
        logging.getLogger(__name__).error("Service database operation failed")
        raise HTTPException(status_code=503, detail="This service is temporarily unavailable. Please try again.") from None


def create_app(service, database):
    started = time.time()

    @asynccontextmanager
    async def lifespan(app):
        try:
            database.initialize()
        except Exception:
            logging.getLogger(__name__).error("Database unavailable during startup")
        yield

    app = FastAPI(title=service.replace("-", " ").title(), version="1.1.0", lifespan=lifespan)

    @app.get("/health")
    def health():
        return {"service": service, "status": "healthy", "environment": os.getenv("APP_ENV", "local"),
                "uptime_seconds": round(time.time() - started, 2)}

    @app.get("/ready")
    def ready():
        run(database.check)
        return {"service": service, "ready": True}

    @app.middleware("http")
    async def private_responses(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    return app


class DeliveryProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(min_length=7, max_length=25, pattern=r"^\+?[0-9 ()-]+$")
    address: str = Field(min_length=5, max_length=250)
    city: str = Field(min_length=2, max_length=80)
    state: str = Field(min_length=2, max_length=80)
    country: Literal["Nigeria"] = "Nigeria"

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value):
        if not 7 <= sum(character.isdigit() for character in value) <= 15:
            raise ValueError("Enter a valid phone number")
        return value
