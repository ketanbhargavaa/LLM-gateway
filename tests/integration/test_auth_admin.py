from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import ADMIN, BODY, auth, make_settings, new_key


def chat(client, headers):
    return client.post("/v1/chat/completions", json=BODY, headers=headers)


def test_missing_key_is_401(client):
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "missing_api_key"
    assert r.headers["www-authenticate"] == "Bearer"


def test_wrong_key_is_401(client):
    r = chat(client, {"Authorization": "Bearer gw-not-a-real-key"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_api_key"


def test_non_bearer_scheme_is_rejected(client, key):
    assert chat(client, {"Authorization": f"Basic {key['key']}"}).status_code == 401


def test_created_key_works_and_secret_is_not_listed(client):
    created = new_key(client, name="mobile app")
    assert created["key"].startswith("gw-")
    assert chat(client, auth(created)).status_code == 200

    listed = client.get("/admin/keys", headers=ADMIN).json()
    assert [k["name"] for k in listed] == ["mobile app"]
    assert "key" not in listed[0]
    assert "key_hash" not in listed[0]
    assert created["key"] not in client.get("/admin/keys", headers=ADMIN).text


def test_key_is_stored_hashed(client):
    from sqlalchemy import select

    from app.db.models import ApiKey

    created = new_key(client)

    async def read():
        async with client.app.state.session_factory() as session:
            return (await session.scalars(select(ApiKey))).one()

    row = client.portal.call(read)
    assert row.key_hash != created["key"]
    assert created["key"] not in (row.key_hash, row.key_prefix)
    assert len(row.key_hash) == 64


def test_revoked_key_stops_working(client):
    created = new_key(client)
    assert chat(client, auth(created)).status_code == 200
    assert client.delete(f"/admin/keys/{created['id']}", headers=ADMIN).status_code == 204
    assert chat(client, auth(created)).status_code == 401


def test_revoking_unknown_key_is_404(client):
    assert client.delete("/admin/keys/999", headers=ADMIN).status_code == 404


def test_admin_endpoints_reject_missing_wrong_and_client_keys(client, key):
    assert client.get("/admin/keys").status_code == 401
    assert client.get("/admin/keys", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/admin/keys", headers=auth(key)).status_code == 401
    assert client.get("/providers/status", headers=auth(key)).status_code == 401


def test_admin_is_disabled_without_admin_key():
    with TestClient(create_app(make_settings(admin_api_key=None))) as c:
        r = c.get("/admin/keys", headers=ADMIN)
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "admin_disabled"


def test_key_creation_validates_input(client):
    assert client.post("/admin/keys", json={"name": ""}, headers=ADMIN).status_code == 422
    r = client.post("/admin/keys", json={"name": "x", "rate_limit_per_minute": 0}, headers=ADMIN)
    assert r.status_code == 422
    assert (
        client.post(
            "/admin/keys", json={"name": "x", "monthly_budget_usd": -1}, headers=ADMIN
        ).status_code
        == 422
    )
