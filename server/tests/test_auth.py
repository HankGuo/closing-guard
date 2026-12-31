"""Hub bind defaults and Bearer-token authentication."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app import auth, config, db
from app.main import app
from .conftest import auth_headers


@pytest.fixture(autouse=True)
def isolated_auth(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("CG_API_TOKEN", "closing-guard-test-token")
    monkeypatch.setenv("CG_TOKEN_FILE", str(tmp_path / "hub.token"))
    auth.reset_token_cache()
    db.init_db()
    yield
    auth.reset_token_cache()


def test_default_bind_host_is_loopback(monkeypatch):
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("CG_HOST", raising=False)
    assert config.hub_bind_host() == "127.0.0.1"


def test_lan_bind_requires_explicit_host(monkeypatch):
    monkeypatch.setenv("HOST", "0.0.0.0")
    assert config.hub_bind_host() == "0.0.0.0"
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.setenv("CG_HOST", "0.0.0.0")
    assert config.hub_bind_host() == "0.0.0.0"


def test_health_stays_public():
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert "version" in response.json()
    assert "token" not in response.json()


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/sessions"),
        ("post", "/api/sessions"),
        ("get", "/api/checklists"),
        ("get", "/api/hooks/runs"),
        ("post", "/api/hooks/trigger"),
        ("get", "/api/sessions/ses_missing/report.pdf"),
        ("post", "/api/sessions/ses_missing/confirm"),
        ("get", "/api/evidence/ev_missing/image"),
        ("get", "/api/handovers"),
        ("get", "/api/duties"),
    ],
)
def test_unauthenticated_hub_endpoints_are_rejected(method, path):
    client = TestClient(app)
    request = getattr(client, method)
    kwargs = {}
    if method == "post" and path == "/api/sessions":
        kwargs["json"] = {"store_name": "demo", "checklist_id": "restaurant_closing", "operator": "pytest"}
    elif method == "post" and path == "/api/hooks/trigger":
        kwargs["json"] = {"store_id": "shop"}
    elif method == "post" and path.endswith("/confirm"):
        kwargs["json"] = {"checkpoint_id": "gas_valve", "action": "confirm", "note": "n"}
    response = request(path, **kwargs)
    assert response.status_code == 401
    assert response.json()["detail"] == "unauthorized"
    assert response.headers.get("www-authenticate", "").startswith("Bearer")


def test_wrong_token_is_rejected():
    client = TestClient(app)
    response = client.get("/api/sessions", headers={"Authorization": "Bearer wrong-token-value"})
    assert response.status_code == 401


def test_authenticated_requests_succeed():
    client = TestClient(app, headers=auth_headers())
    listed = client.get("/api/sessions")
    assert listed.status_code == 200
    created = client.post(
        "/api/sessions",
        json={"store_name": "auth shop", "checklist_id": "restaurant_closing", "operator": "pytest"},
    )
    assert created.status_code == 200
    session_id = created.json()["id"]
    fetched = client.get(f"/api/sessions/{session_id}")
    assert fetched.status_code == 200
    confirm = client.post(
        f"/api/sessions/{session_id}/confirm",
        json={"checkpoint_id": "gas_valve", "action": "confirm", "note": "too early"},
    )
    assert confirm.status_code == 400
    report = client.get(f"/api/sessions/{session_id}/report.pdf")
    assert report.status_code == 409
    hook = client.post("/api/hooks/trigger", json={"store_id": "auth-shop", "checklist_id": "restaurant_closing"})
    assert hook.status_code == 200
    runs = client.get("/api/hooks/runs")
    assert runs.status_code == 200


def test_login_cookie_unlocks_browser_requests():
    client = TestClient(app)
    denied = client.get("/api/auth/status")
    assert denied.status_code == 200
    assert denied.json() == {"required": True, "authenticated": False}

    bad = client.post("/api/auth/login", json={"token": "wrong-token-value"})
    assert bad.status_code == 401

    login = client.post("/api/auth/login", json={"token": os.environ["CG_API_TOKEN"]})
    assert login.status_code == 200
    assert login.json() == {"ok": True}
    assert client.get("/api/auth/status").json()["authenticated"] is True
    assert client.get("/api/sessions").status_code == 200


def test_generated_token_is_persisted(monkeypatch, tmp_path):
    monkeypatch.delenv("CG_API_TOKEN", raising=False)
    token_file = tmp_path / "generated.token"
    monkeypatch.setenv("CG_TOKEN_FILE", str(token_file))
    auth.reset_token_cache()
    first = auth.current_token()
    assert len(first) >= auth.MIN_TOKEN_LENGTH
    assert token_file.read_text(encoding="utf-8").strip() == first
    auth.reset_token_cache()
    assert auth.current_token() == first
