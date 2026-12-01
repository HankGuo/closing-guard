from fastapi.testclient import TestClient

from app import hooks
from app.main import app


def test_event_trigger_hook_idempotency_and_checklists():
    hooks.reset_for_tests()
    client = TestClient(app)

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
