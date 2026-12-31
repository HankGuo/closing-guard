import pytest
from fastapi.testclient import TestClient

from app import db, hooks
from app.main import app
from .conftest import auth_headers


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "hooks.db")
    monkeypatch.delenv("CG_ALERT_WEBHOOK_URL", raising=False)
    db.init_db()


def test_event_trigger_hook_idempotency_and_checklists():
    client = TestClient(app, headers=auth_headers())

    cls = client.get("/api/checklists").json()
    ids = {c["id"] for c in cls}
    assert "restaurant_closing" in ids
    assert "restaurant_full_3guan1bi" in ids
    assert "cafe_tea_closing" in ids

    r1 = client.post(
        "/api/hooks/trigger",
        json={
            "store_id": "s_chengdu_01",
            "store_name": "老张牛肉面（玉林店）",
            "checklist_id": "restaurant_full_3guan1bi",
            "event": "lights_off",
            "source": "mijia_switch",
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["deduplicated"] is False
    assert body1["session_id"].startswith("ses_")

    # Duplicate trigger inside 5-min window must be idempotent
    r2 = client.post(
        "/api/hooks/trigger",
        json={
            "store_id": "s_chengdu_01",
            "store_name": "老张牛肉面（玉林店）",
            "checklist_id": "restaurant_full_3guan1bi",
            "event": "lights_off",
            "source": "mijia_switch",
        },
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["deduplicated"] is True
    assert body2["session_id"] == body1["session_id"]

    runs = client.get("/api/hooks/runs").json()
    assert len(runs) == 1

    assert runs[0]["session_status"] == "open"
    assert runs[0]["capture_count"] == 0
    assert runs[0]["notification"]["delivered"] is False


def test_invalid_request_creates_no_dangling_session():
    client = TestClient(app, headers=auth_headers())
    for payload in [
        {"store_id": "shop", "checklist_id": "missing"},
        {"store_id": "shop", "notify_webhook_url": "https://example.invalid/events"},
        {"store_id": " "},
    ]:
        assert client.post("/api/hooks/trigger", json=payload).status_code in (400, 422)
    assert not db.list_sessions()
    assert not hooks.list_runs()


def test_simultaneous_duplicates_have_one_session():
    from concurrent.futures import ThreadPoolExecutor

    def reserve(_):
        return db.register_hook(
            store_id="shop", store_name="test", checklist_id="restaurant_closing",
            operator="test", source="test", event="lights_off", window_secs=300,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        runs = list(pool.map(reserve, range(12)))
    assert len({run_id for run_id, _ in runs}) == 1
    assert sum(not duplicate for _, duplicate in runs) == 1
    assert len(db.list_sessions()) == 1
    assert hooks.list_runs()[0]["notification"] == {"channel": "pending", "delivered": False}


def test_window_expires_and_different_events_are_independent():
    client = TestClient(app, headers=auth_headers())
    first = client.post("/api/hooks/trigger", json={"store_id": "shop"}).json()
    other = client.post("/api/hooks/trigger", json={"store_id": "shop", "event": "door"}).json()
    assert first["run_id"] != other["run_id"]
    with db.get_conn() as conn:
        conn.execute("UPDATE hook_runs SET received_at=0 WHERE run_id=?", (first["run_id"],))
    again = client.post("/api/hooks/trigger", json={"store_id": "shop"}).json()
    assert first["session_id"] != again["session_id"]
    assert len(db.list_sessions()) == 3
