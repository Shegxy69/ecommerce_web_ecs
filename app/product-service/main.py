from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
import logging
import os
import secrets
import time
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from repository import DuplicateProductError, ProductRepository

logger = logging.getLogger(__name__)
START_TIME = time.time()
repository = ProductRepository()


@asynccontextmanager
async def lifespan(app):
    try:
        repository.initialize()
    except Exception:
        logger.error("Product database unavailable during startup")
    yield


app = FastAPI(title="Product Service", version="1.1.0", lifespan=lifespan)
app.mount("/products/images", StaticFiles(directory=Path(__file__).parent / "images"), name="product-images")


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str = Field(min_length=1, max_length=1000)
    category: str = Field(min_length=1, max_length=60)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: Literal["NGN"] = "NGN"
    image_url: str = Field(max_length=2048)
    stock: int = Field(default=0, ge=0, le=1000000)

    @field_validator("name", "description", "category")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Must not be blank")
        return value.strip()

    @field_validator("image_url")
    @classmethod
    def valid_image(cls, value):
        if not value.startswith(("https://", "/products/images/")):
            raise ValueError("Use an HTTPS image or a bundled product image")
        return value


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, min_length=1, max_length=1000)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    stock: int | None = Field(default=None, strict=True, ge=0, le=1000000)

    @model_validator(mode="after")
    def has_updates(self):
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Provide at least one non-null product update")
        return self


def admin_access(x_api_key: str | None = Header(default=None)):
    key = os.getenv("PRODUCT_ADMIN_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Product administration is not configured")
    if not x_api_key or not secrets.compare_digest(x_api_key, key):
        raise HTTPException(status_code=401, detail="Invalid product administration key")


def database_action(action, *args):
    try:
        return action(*args)
    except Exception:
        logger.error("Product database operation failed")
        raise HTTPException(status_code=503, detail="The product catalog is temporarily unavailable") from None


@app.get("/health")
def health():
    return {
        "service": "product-service",
        "status": "healthy",
        "environment": os.getenv("APP_ENV", "local"),
        "uptime_seconds": round(time.time() - START_TIME, 2),
    }

@app.get("/ready")
def ready():
    database_action(repository.check)
    return {"ready": True, "service": "product-service"}

@app.get("/products")
def list_products():
    items = database_action(repository.list_products)
    return {"service": "product-service", "items": items, "total": len(items)}


@app.get("/products/{product_id:int}")
def get_product(product_id: int):
    item = database_action(repository.get_product, product_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return item


@app.get("/products/categories")
def categories():
    items = database_action(repository.list_products)
    names = sorted({item["category"] for item in items})
    return {"service": "product-service", "items": [
        {"name": name, "count": sum(item["category"] == name for item in items)} for name in names]}


@app.patch("/products/{product_id:int}", dependencies=[Depends(admin_access)])
def update_product(product_id: int, changes: ProductUpdate):
    item = database_action(repository.update_product, product_id, changes.model_dump(exclude_unset=True))
    if item is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"service": "product-service", "item": item}


@app.post("/products", status_code=201, dependencies=[Depends(admin_access)])
def create_product(product: ProductCreate):
    try:
        item = repository.create_product(product.model_dump())
    except DuplicateProductError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except Exception:
        logger.error("Unable to create product")
        raise HTTPException(status_code=503, detail="The product catalog is temporarily unavailable") from None
    return {"service": "product-service", "created": True, "item": item}
