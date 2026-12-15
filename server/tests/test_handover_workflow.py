"""Pilot acceptance: hand over one incomplete checklist without certifying it."""

import os

import pytest

from .test_hook_restart import CHECKLIST, ROOT, hub, local_vision

NOTE = "Retake the front picture before marking the checklist done."
PAYLOAD = {"sender": "Evening lead", "recipient": "Morning lead", "note": NOTE}


def start(client):
    return client.post("/api/sessions", json={
        "store_name": "Pilot shop",
        "checklist_id": "local_acceptance",
        "operator": "Evening lead",
    }).raise_for_status().json()["id"]


def test_handover_is_not_completion_and_survives_restart(tmp_path):
    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    with local_vision() as model:
        with hub(tmp_path, model) as client:
            sid = start(client)
            handover_path = f"/api/sessions/{sid}/handover"
            assert client.get("/api/handovers").json()["sessions"][0]["issues"][0]["next_action"] == "capture"
            assert client.post(handover_path, json={**PAYLOAD, "recipient": "evening LEAD"}).status_code == 422
            first = client.post(handover_path, json=PAYLOAD).raise_for_status().json()
            assert first["issues"][0]["next_action"] == "capture"
            assert client.post(handover_path, json=PAYLOAD).status_code == 409

        with hub(tmp_path, model) as client:
            records = client.get(handover_path).raise_for_status().json()
            assert records["history"][0]["id"] == first["id"]
            assert records["current"]["waiting_ack"] is True
            image = ROOT / "data/samples/door_locked.jpg"
            res = client.post(
                f"/api/sessions/{sid}/capture",
                data={"checkpoint_id": "test_card", "source": "fixture"},
                files={"file": (image.name, image.read_bytes(), "image/jpeg")},
            ).raise_for_status().json()
            records = client.get(handover_path).json()
            assert records["history"][0]["issues"][0]["next_action"] == "capture"
            assert records["current"]["issues"][0]["next_action"] == "review"
            assert records["current"]["issues"][0]["evidence_id"] == res["id"]
            second = client.post(
                handover_path, json={**PAYLOAD, "previous_handover_id": first["id"]},
            ).raise_for_status().json()

            ack = {"acknowledged_by": PAYLOAD["recipient"]}
            assert client.post(f"{handover_path}/{first['id']}/ack", json=ack).status_code == 409
            ack_path = f"{handover_path}/{second['id']}/ack"
            assert client.post(ack_path, json={"acknowledged_by": "Overlap"}).status_code == 422
            acknowledged = client.post(ack_path, json=ack).raise_for_status().json()
            assert acknowledged["acknowledged_by"] == PAYLOAD["recipient"]
            assert client.post(ack_path, json=ack).raise_for_status().json() == acknowledged
            assert client.get(f"/api/sessions/{sid}").json()["status"] == "open"
            assert client.post(f"/api/sessions/{sid}/complete").status_code == 409
            assert client.get(f"/api/sessions/{sid}/report.pdf").status_code == 409
            client.post(f"/api/sessions/{sid}/confirm", json={
                "checkpoint_id": "test_card", "action": "confirm", "note": "Review fixture",
            }).raise_for_status()
            client.post(f"/api/sessions/{sid}/complete").raise_for_status()
            assert client.get("/api/handovers").json()["sessions"] == []
            done = client.get(handover_path).json()
            assert done["current"]["session_status"] == "completed"
            assert len(done["history"]) == 2


def test_paginate_old_open_tasks_without_closed_history(tmp_path):
    import sqlite3

    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    with local_vision() as model, hub(tmp_path, model) as client:
        first, second = start(client), start(client)
        db = tmp_path / "hub.db"
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE sessions SET created_at = '2025-01-01T00:00:00+00:00' WHERE id = ?", (first,))
            conn.execute("UPDATE sessions SET created_at = '2025-01-02T00:00:00+00:00' WHERE id = ?", (second,))
            for day in range(1, 24):
                conn.execute(
                    "INSERT INTO sessions (id, store_name, checklist_id, operator, status, created_at)"
                    " VALUES (?, 'Pilot shop', 'local_acceptance', 'test', 'completed', ?)",
                    (f"test_{day}", f"2025-02-{day:02}T00:00:00+00:00"),
                )
        # Neither open session is in the recent twenty on Home.
        assert not any(row["status"] == "open" for row in client.get("/api/sessions").json())
        page_1 = client.get("/api/handovers?limit=1").json()
        page_2 = client.get("/api/handovers?limit=1&offset=1").json()
        assert page_1["sessions"][0]["session_id"] == first and page_1["has_next"]
        assert page_2["sessions"][0]["session_id"] == second and not page_2["has_next"]


@pytest.mark.skipif(not os.getenv("CG_BROWSER_PATH"), reason="set CG_BROWSER_PATH to a Chromium executable")
def test_handover_ui_on_built_web(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    assert (ROOT / "web/dist/index.html").is_file(), "Run npm ci && npm run build in web/"
    image = ROOT / "data/samples/door_locked.jpg"
    with local_vision() as model, playwright.sync_playwright() as tools:
        browser = tools.chromium.launch(executable_path=os.environ["CG_BROWSER_PATH"])
        page = browser.new_page()
        page.set_default_timeout(12_000)
        with hub(tmp_path, model) as client:
            sid = start(client)
            page.goto(str(client.base_url))
            page.get_by_role("link", name="交接看板").click()
            page.get_by_role("link", name="打开交接").click()
            page.get_by_text("Test card", exact=True).wait_for()
            page.get_by_role("button", name="发起交接").click()
            page.get_by_label("交班人").fill(PAYLOAD["sender"])
            page.get_by_label("接手人", exact=True).fill(PAYLOAD["recipient"])
            page.get_by_label("给接手人的备注").fill(NOTE)
            page.get_by_role("button", name="保存交接").click()
            page.get_by_text("已在本机记录交接。", exact=False).wait_for()
        with hub(tmp_path, model) as client:
            page.goto(str(client.base_url))
            page.get_by_role("link", name="交接看板").click()
            page.get_by_text("接手人：Morning lead · 待签收", exact=True).wait_for()
            page.get_by_role("link", name="打开交接").click()
            page.get_by_text(NOTE, exact=True).wait_for()
            page.get_by_label("签收姓名").fill(PAYLOAD["recipient"])
            page.get_by_role("button", name="签收交接").click()
            page.get_by_text("已签收交接，检查状态未变。", exact=True).wait_for()
            page.get_by_role("link", name="去该检查点").click()
            page.wait_for_url(f"**/session/{sid}?checkpoint=test_card")
            page.locator('input[type="file"]').set_input_files(str(image))
            page.get_by_role("button", name="人工确认通过").wait_for()
            assert page.get_by_role("button", name="还有 1 项待人工确认").is_disabled()
            page.get_by_role("button", name="人工确认通过").click()
            page.get_by_role("button", name="完成并生成台账").click()
            page.get_by_role("link", name="下载 PDF").wait_for()
            pdf = client.get(f"/api/sessions/{sid}/report.pdf").raise_for_status().content
            assert pdf.startswith(b"%PDF")
        browser.close()
