import sqlite3
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)
HEADERS = {"Authorization": "Bearer " + "a" * 64}
PROFILE = {"name": "Test Customer", "email": "customer@example.test", "phone": "+2348000000000",
           "address": "10 Test Street", "city": "Ikeja", "state": "Lagos", "country": "Nigeria"}


def test_profile_persists_and_only_its_owner_can_read_it(store):
    first = client.put("/users/me", json=PROFILE, headers=HEADERS)
    assert first.status_code == 200
    assert client.get("/users/me", headers=HEADERS).json()["customer"] == PROFILE
    assert client.get("/users/me").status_code == 401
    assert client.get("/users/me", headers={"Authorization": "Bearer " + "b" * 64}).status_code == 404
    assert "customer@example.test" not in client.get("/users").text
    with sqlite3.connect(store) as connection:
        assert "a" * 64 not in str(connection.execute("SELECT * FROM customer_profiles").fetchall())


def test_updates_reuse_the_same_profile_and_deletion_forgets_details():
    first = client.put("/users/me", json=PROFILE, headers=HEADERS).json()
    second = client.put("/users/me", json={**PROFILE, "city": "Yaba"}, headers=HEADERS).json()
    assert first["id"] == second["id"]
    assert client.get("/users/me", headers=HEADERS).json()["customer"]["city"] == "Yaba"
    assert client.delete("/users/me", headers=HEADERS).status_code == 200
    assert client.get("/users/me", headers=HEADERS).status_code == 404


def test_invalid_details_and_missing_tokens_are_rejected():
    assert client.put("/users/me", json=PROFILE).status_code == 401
    assert client.put("/users/me", json={**PROFILE, "email": "invalid"}, headers=HEADERS).status_code == 422
    assert client.put("/users/me", json={**PROFILE, "phone": "-------"}, headers=HEADERS).status_code == 422
