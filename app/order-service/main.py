from contextlib import asynccontextmanager
import logging
import os
import time
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from repository import CheckoutConflict, OrderRepository

logger = logging.getLogger(__name__)
START_TIME = time.time()
repository = OrderRepository()


@asynccontextmanager
async def lifespan(app):
    try:
        repository.initialize()
    except Exception:
        logger.error("Order database unavailable during startup")
    yield


app = FastAPI(title="Order Service", version="1.1.0", lifespan=lifespan)


class CheckoutItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int = Field(strict=True, gt=0)
    quantity: int = Field(strict=True, ge=1, le=99)


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CheckoutItem] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def unique_products(self):
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Each product may appear only once")
        return self


class DeliveryDetails(BaseModel):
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


class CheckoutRequest(QuoteRequest):
    customer: DeliveryDetails
    payment_method: Literal["pay_on_delivery"] = "pay_on_delivery"
    expected_total_kobo: int = Field(strict=True, gt=0)
    access_token: str = Field(pattern=r"^[a-f0-9]{64}$", repr=False)
    cart_token: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$", repr=False)


def database_action(action, *args):
    try:
        return action(*args)
    except CheckoutConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except Exception:
        logger.error("Order database operation failed")
        raise HTTPException(status_code=503, detail="Checkout is temporarily unavailable. Please try again.") from None


@app.middleware("http")
async def private_responses(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
def health():
    return {
        "service": "order-service",
        "status": "healthy",
        "environment": os.getenv("APP_ENV", "local"),
        "uptime_seconds": round(time.time() - START_TIME, 2),
    }

@app.get("/ready")
def ready():
    database_action(repository.check)
    return {"ready": True, "service": "order-service"}

@app.get("/orders")
def order_service():
    return {"service": "order-service", "payment_methods": ["pay_on_delivery"]}


@app.post("/orders/quote")
def quote(request: QuoteRequest):
    return database_action(repository.quote, [item.model_dump() for item in request.items])


@app.post("/orders/checkout", status_code=201)
def checkout(request: CheckoutRequest, response: Response, idempotency_key: UUID = Header()):
    order, created = database_action(repository.checkout, request.model_dump(), str(idempotency_key))
    response.status_code = 201 if created else 200
    return {"service": "order-service", "created": created, "order": order}


@app.get("/orders/{order_id}")
def get_order(order_id: UUID, authorization: str | None = Header(default=None)):
    token = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else ""
    if len(token) != 64:
        raise HTTPException(status_code=401, detail="An order access token is required")
    order = database_action(repository.get_order, str(order_id), token)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return {"service": "order-service", "order": order}
