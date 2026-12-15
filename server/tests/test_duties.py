"""Unit and Hub contract tests; no real stores, images or model servers required."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app import db, duties
from .test_handover_workflow import PAYLOAD
from .test_hook_restart import CHECKLIST, ROOT, hub, local_vision

UTC = timezone.utc
BASE = {
    "store": "Pilot shop",
    "responsible": "Shift lead",
    "checklist": "restaurant_closing",
    "zone": "UTC",
    "first": "2026-12-15",
    "days": 1,
    "weekdays": list(range(7)),
    "start": "22:00",
    "end": "01:00",
}


def active_plan():
    now = datetime.now(UTC)
    begin = now - timedelta(minutes=20)
    return {
        **BASE,
        "first": begin.date().isoformat(),
        "start": begin.strftime("%H:%M"),
        "end": (now + timedelta(minutes=40)).strftime("%H:%M"),
        "checklist": "local_acceptance",
    }


def publish_http(client, plan):
    preview = client.post("/api/duties/preview", json=plan).raise_for_status().json()
    return (
        client.post("/api/duties/publish", json={"plan": plan, "fingerprint": preview["fingerprint"]})
        .raise_for_status()
        .json()["ids"]
    )


@pytest.mark.unit
def test_cross_midnight_weekdays_fixed_in_local_business_day():
    plan = duties.Plan(**{**BASE, "days": 7, "weekdays": [1, 3], "zone": "Asia/Shanghai"})
    slots = duties.windows(plan, datetime(2026, 12, 15, 12, tzinfo=UTC))
    assert len(slots) == 2
    assert slots[0] == {"day": "2026-12-15", "starts": "2026-12-15T14:00:00+00:00", "due": "2026-12-15T17:00:00+00:00"}
    assert slots[1]["day"] == "2026-12-17"


@pytest.mark.unit
@pytest.mark.parametrize("day,clock", [("2026-03-08", "02:30"), ("2026-11-01", "01:30")])
def test_no_silent_dst_gap_or_fold(day, clock):
    plan = duties.Plan(**{**BASE, "first": day, "start": clock, "end": "05:00", "zone": "America/New_York"})
    with pytest.raises(HTTPException, match="夏令时"):
        duties.windows(plan, datetime.fromisoformat(day + "T00:00:00+00:00"))


@pytest.mark.unit
def test_invalid_recurrence_backfill_or_unknown_zone():
    for overrides in [
        {"weekdays": []},
        {"weekdays": [7]},
        {"days": 32},
        {"days": True},
        {"end": "25:00"},
        {"end": "21:2３"},
        {"store": " "},
        {"bypass": True},
    ]:
        with pytest.raises(ValueError):
            duties.Plan(**{**BASE, **overrides})
    for overrides in [{"zone": "Not/AZone"}, {"start": "01:00"}, {"start": "02:00", "end": "22:00"}, {"weekdays": [3]}]:
        with pytest.raises(HTTPException):
            duties.windows(duties.Plan(**{**BASE, **overrides}), datetime(2026, 12, 15, 12, tzinfo=UTC))
    with pytest.raises(HTTPException, match="追填"):
        duties.windows(duties.Plan(**BASE), datetime(2026, 12, 16, 1, tzinfo=UTC))


@pytest.mark.unit
def test_seal_requires_chain_and_capture_and_late_is_not_on_time():
    row = {
        "cancelled_at": None,
        "session_id": "s",
        "session_status": "completed",
        "captures": 1,
        "chain_hash": "sealed",
        "created_at": "2026-12-15T22:30:00+00:00",
        "due": "2026-12-16T00:00:00+00:00",
        "completed_at": "2026-12-16T00:00:00+00:00",
    }
    now = "2026-12-16T01:00:00+00:00"
    assert duties.timing(row, now) == "on_time"
    for bad in [
        {"chain_hash": None},
        {"captures": 0},
        {"completed_at": None},
        {"completed_at": "2026-12-15T22:00:00+00:00"},
    ]:
        assert duties.timing({**row, **bad}, now) == "unknown"
    assert duties.timing({**row, "completed_at": "2026-12-16T00:00:01+00:00"}, now) == "late"


@pytest.fixture()
def clock(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "clock.db")
    tick = ["2026-12-15T18:00:00+00:00"]
    monkeypatch.setattr(db, "now_iso", lambda: tick[0])
    db.init_db()
    return tick


def reserve(plan):
    preview = duties.preview(plan)
    return duties.publish(duties.Publication(plan=plan, fingerprint=preview["fingerprint"]))["ids"]


def local_board():
    return duties.board(date(2026, 12, 15), 14, None)


def test_no_invocation_still_missed_after_restart_late_claim_review_does_not_close(clock):
    key = reserve(duties.Plan(**BASE))[0]
    claim = duties.Claim(operator="Shift lead")
    review = duties.Note(author="Manager", reason="Revisit the handoff procedure")
    assert local_board()["rows"][0]["state"] == "planned"
    with pytest.raises(HTTPException):
        duties.claim(key, claim)
    clock[0] = "2026-12-15T22:00:00+00:00"
    assert local_board()["rows"][0]["state"] == "due"
    with pytest.raises(HTTPException):
        duties.review(key, review)
    with pytest.raises(HTTPException):
        duties.cancel(key, review)
    clock[0] = "2026-12-16T01:00:00+00:00"
    db.init_db()
    missing = local_board()
    assert not db.list_sessions()
    assert missing["summary"]["missing"] == missing["summary"]["due"] == 1
    duties.review(key, review)
    with pytest.raises(HTTPException):
        duties.review(key, review)
    assert local_board()["summary"]["missing"] == 1
    sid = duties.claim(key, claim)["session"]
    assert db.get_session(sid)["status"] == "open"
    summary = local_board()["summary"]
    assert summary["overdue"] == summary["not_linked_at_deadline"] == 1 and summary["on_time"] == 0
    with pytest.raises(HTTPException):
        duties.cancel(key, review)


def test_plan_conflict_is_atomic_and_cancelled_rows_are_retained(clock):
    plan = duties.Plan(**{**BASE, "days": 3})
    fp = duties.preview(plan)["fingerprint"]
    assert not local_board()["rows"]
    key = reserve(duties.Plan(**{**BASE, "first": "2026-12-16"}))[0]
    with pytest.raises(HTTPException, match="重叠"):
        duties.publish(duties.Publication(plan=plan, fingerprint=fp))
    assert len(local_board()["rows"]) == 1
    duties.cancel(key, duties.Note(author="Ops", reason="Closed for renovation"))
    reserve(plan)
    clock[0] = "2026-12-18T10:00:00+00:00"
    board = local_board()
    assert len(board["rows"]) == 4 and board["summary"]["due"] == board["summary"]["missing"] == 3
    assert any(r["cancel_reason"] == "Closed for renovation" for r in board["rows"])


def test_late_window_cannot_take_over_next_shift(clock):
    key = reserve(duties.Plan(**BASE))[0]
    reserve(duties.Plan(**{**BASE, "first": "2026-12-16", "start": "02:00", "end": "03:00"}))
    assert duties.options(key)["late_until"] == "2026-12-16T02:00:00+00:00"
    clock[0] = "2026-12-16T02:00:00+00:00"
    with pytest.raises(HTTPException, match="补查窗口"):
        duties.claim(key, duties.Claim(operator="Late staff"))
    assert not db.list_sessions()


def test_reporting_refuses_partial_results_and_groups_templates(clock, monkeypatch):
    calls = []
    original = duties.template_key

    def spy(k):
        calls.append(k)
        return original(k)

    with db.get_conn() as conn:
        conn.executemany(
            "INSERT INTO closing_duties (id,store,checklist,responsible,zone,day,starts,due,planned,template)"
            " VALUES(?,?,'restaurant_closing','Lead','UTC','2026-12-15','2026-12-15T10:00:00+00:00',"
            "'2026-12-15T11:00:00+00:00','2026-12-15T09:00:00+00:00','old')",
            [(f"d{i}", f"store{i}") for i in range(500)],
        )
    monkeypatch.setattr(duties, "template_key", spy)
    summary = local_board()["summary"]
    assert summary["missing"] == summary["due"] == summary["flagged"] == 500
    assert calls == ["restaurant_closing"]
    reserve(duties.Plan(**BASE))
    with pytest.raises(HTTPException, match="500"):
        local_board()


@pytest.mark.skipif(os.name == "nt", reason="Uvicorn inherited sockets require POSIX")
def test_http_concurrent_publish_claim_and_template_change(tmp_path):
    cfg = tmp_path / "local_acceptance.yaml"
    cfg.write_text(CHECKLIST, encoding="utf-8")
    plan = active_plan()
    with hub(tmp_path, "http://127.0.0.1:1") as client:
        fp = client.post("/api/duties/preview", json=plan).raise_for_status().json()["fingerprint"]
        body = {"plan": plan, "fingerprint": fp}
        cfg.write_text(CHECKLIST.replace("Test card", "New standard"), encoding="utf-8")
        assert client.post("/api/duties/publish", json=body).status_code == 409
        cfg.write_text(CHECKLIST, encoding="utf-8")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: client.post("/api/duties/publish", json=body), range(2)))
        assert sorted(r.status_code for r in results) == [201, 409]
        key = next(r for r in results if r.status_code == 201).json()["ids"][0]
        url = f"/api/duties/{key}/claim"
        cfg.write_text(CHECKLIST.replace("Test card", "Changed"), encoding="utf-8")
        assert client.post(url, json={"operator": "X"}).status_code == 409
        assert client.get("/api/duties").json()["summary"]["flagged"] == 1
        cfg.write_text(CHECKLIST, encoding="utf-8")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: client.post(url, json={"operator": "X"}), range(2)))
        assert len({r.raise_for_status().json()["session"] for r in results}) == 1
        assert sorted(r.json()["reused"] for r in results) == [False, True]
        assert client.post(url, json={"operator": "Y"}).status_code == 409
        assert len(client.get("/api/sessions").json()) == 1


@pytest.mark.skipif(os.name == "nt", reason="Uvicorn inherited sockets require POSIX")
def test_real_http_hook_review_reuse_exact_image_no_new_signoff(tmp_path):
    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    plan = active_plan()
    sample = (ROOT / "data/samples/door_locked.jpg").read_bytes()
    with local_vision() as vision:
        with hub(tmp_path, vision) as client:
            original = client.post(
                "/api/sessions", json={"store_name": plan["store"], "checklist_id": plan["checklist"]}
            ).json()["id"]
            upload = {"checkpoint_id": "test_card", "source": "upload"}
            image = {"file": ("sample.jpg", sample)}
            client.post(f"/api/sessions/{original}/capture", data=upload, files=image).raise_for_status()
            key = publish_http(client, plan)[0]
            other = client.post(
                "/api/sessions", json={"store_name": "Different shop", "checklist_id": plan["checklist"]}
            ).json()["id"]
            hook = (
                client.post(
                    "/api/hooks/trigger",
                    json={"store_id": "A", "store_name": plan["store"], "checklist_id": plan["checklist"]},
                )
                .raise_for_status()
                .json()
            )
            sid = hook["session_id"]
            url = "/api/duties/" + key
            candidates = client.get(url + "/options").raise_for_status().json()["checks"]
            assert sid in {r["id"] for r in candidates} and other not in {r["id"] for r in candidates}
            assert client.post(url + "/claim", json={"operator": "Test", "existing": other}).status_code == 409
            assert client.post(url + "/claim", json={"operator": "Test"}).status_code == 409
            assert client.get("/api/duties").json()["rows"][0]["unlinked"]
            client.post(url + "/claim", json={"operator": "Test", "existing": sid}).raise_for_status()
            path = "/api/sessions/" + sid
            note = client.post(path + "/handover", json=PAYLOAD).raise_for_status().json()
            client.post(path + "/capture", data=upload, files=image).raise_for_status()
        with hub(tmp_path, vision) as client:
            row = client.get("/api/duties").raise_for_status().json()["rows"][0]
            assert row["repeated"] and row["waiting"] and not row["sampled"]
            assert row["state"] == "started"
            pair = client.get(url + "/repeats").raise_for_status().json()
            assert not pair["more"] and len(pair["matches"]) == 1
            assert pair["matches"][0]["prior_session_id"] == original
            assert pair["matches"][0]["session_id"] == sid
            assert not {"image_path", "operator", "human_note"}.intersection(pair["matches"][0])
            assert client.post(path + "/complete").status_code == 409
            client.post(
                path + "/handover/" + note["id"] + "/ack", json={"acknowledged_by": PAYLOAD["recipient"]}
            ).raise_for_status()
            assert not client.get("/api/duties").json()["rows"][0]["waiting"]
            assert client.post(path + "/complete").status_code == 409
            client.post(path + "/confirm", json={"checkpoint_id": "test_card", "action": "confirm"}).raise_for_status()
            client.post(path + "/complete").raise_for_status()
            assert client.get(path + "/report.pdf").content.startswith(b"%PDF")
            final = client.get("/api/duties").json()
            assert final["rows"][0]["state"] == "on_time" and final["summary"]["flagged"] == 1
            assert final["summary"]["due"] == final["summary"]["on_time"] == 0
