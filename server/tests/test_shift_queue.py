"""The live queue is a summary, not a batch sign-off."""
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import db, handovers
from .test_handover_workflow import PAYLOAD, start
from .test_hook_restart import CHECKLIST, ROOT, hub, local_vision


def selected(client):
    return [{"session_id": item["session_id"], "revision": item["revision"]}
            for item in client.get("/api/handovers").raise_for_status().json()["sessions"]]


def test_bad_batch_shape_rejected():
    with pytest.raises(ValueError):
        handovers.BatchRequest(**PAYLOAD, items=[])
    with pytest.raises(ValueError):
        handovers.BatchRequest(**PAYLOAD, items=[{"session_id": "X", "revision": "bad"}])
    with pytest.raises(ValueError):
        handovers.BatchRequest(**PAYLOAD, items=[{"session_id": "X", "revision": "e" * 64}] * 21)


def test_summary_groups_each_checklist_once_per_request(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "queue.db")
    db.init_db()
    with db.get_conn() as conn:
        for _ in range(20):
            db._insert_session(conn, "Shop", "restaurant_closing", "Fixture")
    counts = {"select": 0, "load": 0}
    load = handovers.load_checklist
    open_conn = db.get_conn

    def spy_query(sql):
        if sql.strip().upper().startswith("SELECT"):
            counts["select"] += 1

    def get_conn():
        conn = open_conn()
        conn.set_trace_callback(spy_query)
        return conn

    def spy_load(key):
        counts["load"] += 1
        return load(key)

    monkeypatch.setattr(db, "get_conn", get_conn)
    monkeypatch.setattr(handovers, "load_checklist", spy_load)
    page = handovers.board(offset=0, limit=20)
    assert len(page.sessions) == 20
    assert all(s.issues for s in page.sessions)
    assert len({s.revision for s in page.sessions}) == 20
    assert counts == {"select": 3, "load": 1}
    handovers.board(offset=0, limit=20)
    assert counts["load"] == 2


def test_batch_rechecks_and_rejects_changed_evidence_without_partial_writes(tmp_path):
    config = tmp_path / "local_acceptance.yaml"
    config.write_text(CHECKLIST, encoding="utf-8")
    with local_vision() as model, hub(tmp_path, model) as client:
        first, second = start(client), start(client)
        endpoint = "/api/handovers/assign"
        stale = selected(client)
        dup = [stale[0]] * 2
        assert client.post(endpoint, json={**PAYLOAD, "items": dup}).status_code == 422
        other = client.post("/api/sessions", json={
            "store_name": "Different", "checklist_id": "local_acceptance", "operator": "Fixture",
        }).raise_for_status().json()["id"]
        assert client.post(endpoint, json={**PAYLOAD, "items": selected(client)}).status_code == 409

        path = f"/api/sessions/{second}"
        sample = (ROOT / "data/samples/door_locked.jpg").read_bytes()
        new = client.post(path + "/capture", data={"checkpoint_id": "test_card", "source": "fixture"},
                          files={"file": ("sample.jpg", sample)}).raise_for_status().json()
        assert client.post(endpoint, json={**PAYLOAD, "items": stale}).status_code == 409
        with sqlite3.connect(tmp_path / "hub.db") as conn:
            assert not conn.execute("SELECT * FROM shift_handovers").fetchall()

        items = [row for row in selected(client) if row["session_id"] != other]
        with ThreadPoolExecutor(max_workers=2) as workers:
            writes = list(workers.map(lambda _: client.post(endpoint, json={**PAYLOAD, "items": items}), range(2)))
        assert sorted(r.status_code for r in writes) == [201, 409]
        assert client.get(path + "/handover").json()["history"][0]["issues"][0]["evidence_id"] == new["id"]
        assert client.get(f"/api/sessions/{first}/handover").json()["current"]["waiting_ack"]
        assert client.post(path + "/complete").status_code == 409
        assert client.get(path + "/report.pdf").status_code == 409
        assert client.post(endpoint, json={**PAYLOAD, "items": [
            item for item in selected(client) if item["session_id"] == first
        ]}).status_code == 409
        config.unlink()
        assert client.post(endpoint, json={**PAYLOAD, "items": [
            item for item in selected(client) if item["session_id"] == other
        ]}).status_code == 409


@pytest.mark.skipif(not os.getenv("CG_BROWSER_PATH"), reason="set CG_BROWSER_PATH for built web test")
def test_queue_browser(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    (tmp_path / "local_acceptance.yaml").write_text(
        CHECKLIST.replace("Local acceptance", "晚班 · 前厅巡检").replace("Test card", "前厅留图")
        + "  - id: aisle\n    name: 货架通道\n    instruction: Review aisle\n    critical: false\n", encoding="utf-8"
    )
    with local_vision() as model, hub(tmp_path, model) as client, playwright.sync_playwright() as tools:
        ids = []
        for name in ["锦江店", "锦江店", "新南门店"]:
            ids.append(client.post("/api/sessions", json={
                "store_name": name, "checklist_id": "local_acceptance", "operator": "测试班组",
            }).raise_for_status().json()["id"])
        sample = (ROOT / "data/samples/door_locked.jpg").read_bytes()
        client.post(f"/api/sessions/{ids[0]}/capture", data={"checkpoint_id": "test_card", "source": "fixture"},
                    files={"file": ("sample.jpg", sample)}).raise_for_status()
        browser = tools.chromium.launch(executable_path=os.environ["CG_BROWSER_PATH"])
        page = browser.new_page(viewport={"width": 1380, "height": 1040})
        page.set_default_timeout(7000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(str(client.base_url))
        page.get_by_role("link", name="交接看板").click()
        search = page.get_by_label("筛选本页巡检")
        search.fill("新南门店")
        assert page.locator(".shift-item").count() == 1
        search.fill("")
        page.get_by_role("button", name="可交接", exact=False).click()
        for sid in ids[:2]:
            page.get_by_label("选择巡检 " + sid).check()
        assert page.get_by_label("选择巡检 " + ids[2]).is_disabled()
        page.get_by_label("交班人").fill("晚班组")
        page.get_by_label("接手人", exact=True).fill("早班组")
        page.get_by_label("共同备注").fill("先核对前厅留图，再补齐货架通道的照片。")
        if os.getenv("QUEUE_SCREENSHOT"):
            page.screenshot(path=os.environ["QUEUE_SCREENSHOT"])
        page.set_viewport_size({"width": 375, "height": 770})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_role("button", name="交接 2 单").click()
        page.get_by_text("已交接 2 单", exact=False).wait_for()
        page.reload()
        page.get_by_role("button", name="等签收", exact=False).click()
        assert page.locator(".shift-item").count() == 2
        assert page.get_by_text("接手人：早班组 · 待签收", exact=True).count() == 2
        page.get_by_role("link", name="打开交接").first.click()
        page.get_by_text("先核对前厅留图，再补齐货架通道的照片。").wait_for()
        assert not errors
        browser.close()
