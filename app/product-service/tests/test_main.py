from fastapi.testclient import TestClient
import pytest
import main
from main import app
from repository import ProductRepository

client = TestClient(app)

@pytest.fixture(autouse=True)
def isolated_catalog(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PRODUCT_ADMIN_KEY", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "products.db"))
    monkeypatch.setattr(main, "repository", ProductRepository())

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_ready():
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["ready"] is True


def test_public_catalog_has_twenty_ngn_products_and_working_images():
    response = client.get("/products")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == len(data["items"]) == 20
    assert len({product["id"] for product in data["items"]}) == 20
    for product in data["items"]:
        assert product["price"] > 0
        assert product["currency"] == "NGN"
        assert product["stock"] > 0
        image = client.get(product["image_url"])
        assert image.status_code == 200
        assert image.headers["content-type"].startswith("image/svg+xml")
    assert data["items"][0]["price"] == 1250000


def test_product_lookup_and_missing_product():
    product = client.get("/products").json()["items"][0]
    assert client.get(f'/products/{product["id"]}').json() == product
    assert client.get("/products/999999").status_code == 404


def test_restart_seeding_preserves_existing_catalog(monkeypatch):
    original = client.get("/products").json()
    monkeypatch.setattr(main, "repository", ProductRepository())
    assert client.get("/products").json() == original


NEW_PRODUCT = {
    "name": "Test Earbuds", "slug": "test-earbuds", "description": "Portable audio.",
    "category": "Audio", "price": "12500.99", "image_url": "/products/images/fallback.svg", "stock": 5,
}


def test_public_visitors_cannot_create_products(monkeypatch):
    assert client.post("/products", json=NEW_PRODUCT).status_code == 503
    monkeypatch.setenv("PRODUCT_ADMIN_KEY", "test-admin-key")
    assert client.post("/products", json=NEW_PRODUCT).status_code == 401


def test_create_persists_exact_price_and_duplicate_slug_is_rejected(monkeypatch):
    monkeypatch.setenv("PRODUCT_ADMIN_KEY", "test-admin-key")
    headers = {"x-api-key": "test-admin-key"}
    response = client.post("/products", json=NEW_PRODUCT, headers=headers)
    assert response.status_code == 201
    product = response.json()["item"]
    assert product["price"] == 12500.99
    monkeypatch.setattr(main, "repository", ProductRepository())
    assert client.get(f'/products/{product["id"]}').json() == product
    assert client.get("/products").json()["total"] == 21
    assert client.post("/products", json=NEW_PRODUCT, headers=headers).status_code == 409


@pytest.mark.parametrize("changes", [
    {"price": -10}, {"price": "1.001"}, {"price": "NaN"}, {"stock": -1},
    {"image_url": "javascript:alert(1)"}, {"name": "  "}, {"currency": "USD"},
])
def test_invalid_products_rejected(changes, monkeypatch):
    monkeypatch.setenv("PRODUCT_ADMIN_KEY", "test-admin-key")
    response = client.post("/products", json={**NEW_PRODUCT, **changes}, headers={"x-api-key": "test-admin-key"})
    assert response.status_code == 422


def test_production_requires_rds_and_liveness_stays_available(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 503
    assert client.get("/products").status_code == 503


def test_database_failure_returns_safe_error_and_recovers(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret-password@unreachable/ecommerce?sslmode=disable")
    response = client.get("/products")
    assert response.status_code == 503
    assert "secret-password" not in response.text
    monkeypatch.delenv("DATABASE_URL")
    assert client.get("/ready").status_code == 200
    assert client.get("/products").json()["total"] == 20


def test_startup_database_failure_does_not_prevent_health(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with TestClient(app) as running_client:
        assert running_client.get("/health").status_code == 200
        assert running_client.get("/ready").status_code == 503


def test_admin_can_change_prices_and_restock(monkeypatch):
    product = client.get("/products").json()["items"][0]
    assert client.patch(f'/products/{product["id"]}', json={"stock": 0}).status_code == 503
    monkeypatch.setenv("PRODUCT_ADMIN_KEY", "test-admin-key")
    headers = {"X-API-Key": "test-admin-key"}
    response = client.patch(f'/products/{product["id"]}', json={"stock": 0, "price": "90000.99"}, headers=headers)
    assert response.status_code == 200
    assert response.json()["item"]["price"] == 90000.99
    assert response.json()["item"]["status"] == "out_of_stock"
    assert client.patch(f'/products/{product["id"]}', json={"stock": 8}, headers=headers).json()["item"]["status"] == "active"
    assert client.patch(f'/products/{product["id"]}', json={"stock": -1}, headers=headers).status_code == 422
    assert client.patch(f'/products/{product["id"]}', json={}, headers=headers).status_code == 422
    assert client.patch(f'/products/{product["id"]}', json={"stock": None}, headers=headers).status_code == 422


def test_categories_include_product_counts():
    response = client.get("/products/categories")
    assert response.status_code == 200
    assert sum(category["count"] for category in response.json()["items"]) == 20
