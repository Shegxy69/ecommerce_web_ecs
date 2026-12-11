import ssl
from unittest.mock import MagicMock

import pg8000.dbapi
import pytest

from repository import CheckoutConflict, OrderRepository


def postgres_repository(monkeypatch):
    connection = MagicMock()
    connect = MagicMock(return_value=connection)
    monkeypatch.setenv("DATABASE_URL", "postgresql://shop:user%40pass@example.rds.amazonaws.com:5432/ecommerce?sslmode=verify-full")
    monkeypatch.setattr(pg8000.dbapi, "connect", connect)
    repository = OrderRepository()
    repository.initialized = True
    return repository, connection, connect


def test_postgres_checks_server_certificate_and_decodes_url(monkeypatch):
    repository, connection, connect = postgres_repository(monkeypatch)
    with repository.connection() as (actual, postgres):
        assert actual is connection and postgres
    settings = connect.call_args.kwargs
    assert settings["password"] == "user@pass"
    assert settings["database"] == "ecommerce"
    assert settings["ssl_context"].check_hostname
    assert settings["ssl_context"].verify_mode == ssl.CERT_REQUIRED
    assert settings["ssl_context"].get_ca_certs()
    connection.commit.assert_called_once()
    connection.close.assert_called_once()


def test_postgres_locks_inventory_and_commits_one_order(monkeypatch):
    repository, connection, _ = postgres_repository(monkeypatch)
    monkeypatch.setenv("DELIVERY_FEE_KOBO", "0")
    cursor = connection.cursor.return_value
    cursor.fetchone.side_effect = [None, (1, "Headphones", 8500000, "NGN", 3, "/products/images/headphones.svg")]
    cursor.rowcount = 1
    request = {"access_token": "a" * 64, "items": [{"product_id": 1, "quantity": 2}],
               "customer": {"name": "Test Customer"}, "expected_total_kobo": 17000000}
    order, created = repository.checkout(request, "checkout-test")
    assert created and order["total_kobo"] == 17000000
    calls = cursor.execute.call_args_list
    assert "pg_advisory_xact_lock" in calls[0].args[0]
    assert any("FOR UPDATE" in call.args[0] for call in calls)
    assert any("UPDATE products SET stock = stock - %s" in call.args[0] for call in calls)
    assert any("INSERT INTO checkout_orders" in call.args[0] for call in calls)
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()


def test_postgres_conflict_rolls_back_and_closes(monkeypatch):
    repository, connection, _ = postgres_repository(monkeypatch)
    connection.cursor.return_value.fetchone.side_effect = [None, (1, "Headphones", 8500000, "NGN", 0, "/image.svg")]
    with pytest.raises(CheckoutConflict):
        repository.checkout({"access_token": "a" * 64, "items": [{"product_id": 1, "quantity": 1}]}, "test")
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    connection.close.assert_called_once()
