"""Real built UI, isolated Uvicorn, browser + local database. No field data."""

import csv
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from io import StringIO

import pytest

from .test_duties import active_plan, publish_http
from .test_hook_restart import CHECKLIST, ROOT, hub, local_vision

pytestmark = pytest.mark.skipif(
    os.name == "nt" or not os.getenv("CG_BROWSER_PATH"),
    reason="Use POSIX and set CG_BROWSER_PATH for built Hub browser tests",
)


def launch(tools, client):
    assert (ROOT / "web/dist/index.html").is_file(), "Build the Hub UI in web/ first"
    browser = tools.chromium.launch(executable_path=os.environ["CG_BROWSER_PATH"])
    page = browser.new_page(viewport={"width": 1330, "height": 1000}, accept_downloads=True)
    page.set_default_timeout(12000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "request",
        lambda req: (
            errors.append(req.url)
            if req.url.startswith("http") and not req.url.startswith(str(client.base_url))
            else None
        ),
    )
    page.goto(str(client.base_url))
    token_box = page.get_by_label("访问令牌")
    if token_box.count():
        token_box.fill(os.environ.get("CG_API_TOKEN", "closing-guard-test-token"))
        page.get_by_role("button", name="进入 Hub").click()
        page.get_by_role("heading", name="输入 Hub 访问令牌").wait_for(state="hidden")
    return browser, page, errors


def test_from_front_door_no_vision_server_and_no_trigger(tmp_path):
    """The stock built UI must surface a missed slot even with all ML servers offline."""
    playwright = pytest.importorskip("playwright.sync_api")
    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    plan = active_plan()
    with hub(tmp_path, "http://127.0.0.1:1") as client, playwright.sync_playwright() as tools:
        browser, page, errors = launch(tools, client)
        page.get_by_role("button", name="核对本周闭店排班").click()
        page.get_by_role("button", name="新增排班").click()
        for label, value in [
            ("门店名称", "=测试店"),
            ("责任班组", "测试班组"),
            ("门店时区", "UTC"),
            ("首个营业日", plan["first"]),
            ("天数", "2"),
            ("开始时间", plan["start"]),
            ("截止时间", plan["end"]),
        ]:
            page.get_by_label(label, exact=True).fill(value)
        page.get_by_role("button", name="预览排班").click()
        page.get_by_text("核对 2 班", exact=False).wait_for()
        assert not client.get("/api/duties").json()["rows"]
        page.get_by_role("button", name="确认发布班次").click()
        page.get_by_role("button", name="取消未来班次").click()
        page.get_by_label("记录人").fill("测试店长")
        page.get_by_label("取消原因").fill("装修停业")
        page.get_by_role("button", name="确认取消班次").click()
        page.locator(".d-status.cancelled").wait_for()

        # Simulate another store reaching its deadline in this temporary DB;
        # the product has no endpoint to create or alter historical duties.
        key = publish_http(client, {**plan, "store": "人民路店"})[0]
        now = datetime.now(timezone.utc).replace(microsecond=0)
        with sqlite3.connect(tmp_path / "hub.db") as conn:
            conn.execute(
                "UPDATE closing_duties SET planned=?, starts=?, due=? WHERE id=?",
                (
                    (now - timedelta(hours=2)).isoformat(),
                    (now - timedelta(hours=1)).isoformat(),
                    (now - timedelta(minutes=3)).isoformat(),
                    key,
                ),
            )
        page.reload()
        page.locator(".d-status.missing").wait_for()
        page.get_by_role("button", name="补充复盘").click()
        page.get_by_label("记录人").fill("测试店长")
        page.get_by_label("原因与下次防漏措施").fill("复核设备与值班表")
        page.get_by_role("button", name="记入复盘").click()
        page.get_by_text("复盘 / 测试店长：复核设备与值班表").wait_for()
        assert page.locator(".d-status.missing").is_visible()
        assert not client.get("/api/sessions").json()
        if os.getenv("DUTY_SCREENSHOT"):
            page.screenshot(path=os.environ["DUTY_SCREENSHOT"], full_page=True)
        page.set_viewport_size({"width": 375, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_text("门店复盘摘要 · 2 店").click()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        with page.expect_download() as brief:
            page.get_by_role("button", name="下载简报 TXT").click()
        text = brief.value.path().read_text(encoding="utf-8-sig")
        assert "按时封存/到期 0/1  截止前未关联 1  尚未封存 1  待复盘 0" in text
        assert "人民路店" in text and "=测试店" in text
        assert not any(item in text for item in ["测试店长", "测试班组", "复核设备与值班表", "装修停业"])
        page.get_by_role("button", name="只看 人民路店").click()
        page.get_by_text("门店复盘摘要 · 1 店").click()
        assert page.locator(".d-row").count() == 1
        page.get_by_role("button", name="恢复同期全部门店").click()
        page.get_by_text("门店复盘摘要 · 2 店").wait_for()
        with page.expect_download() as download:
            page.get_by_role("button", name="下载查询范围 CSV").click()
        csv_body = download.value.path().read_text(encoding="utf-8-sig")
        rows = list(csv.DictReader(StringIO(csv_body)))
        assert len(rows) == 3
        assert any(row["门店"] == "'=测试店" and row["状态"] == "已取消" for row in rows)
        assert any(row["状态"] == "到期未关联" and row["有复盘"] == "1" for row in rows)
        assert not any(text in csv_body for text in ["装修停业", "测试店长", "测试班组", "复核设备与值班表"])
        page.get_by_role("button", name="按班开单").click()
        page.get_by_label("当前操作人").fill("当班员工")
        page.get_by_role("button", name="创建并进入检查").click()
        page.wait_for_url("**/session/*")
        assert page.get_by_role("button", name="完成并生成台账").is_disabled()
        page.get_by_role("link", name="闭店排班").click()
        page.locator(".d-status.started").wait_for()
        assert client.get("/api/duties").json()["summary"]["missing"] == 1
        assert not errors
        browser.close()


def test_device_event_reconciled_through_browser_with_fixed_vision(tmp_path):
    """Stub at VLM HTTP boundary only. Sample must be visible after human sign-off."""
    playwright = pytest.importorskip("playwright.sync_api")
    (tmp_path / "local_acceptance.yaml").write_text(CHECKLIST, encoding="utf-8")
    with local_vision() as vision, hub(tmp_path, vision) as client, playwright.sync_playwright() as tools:
        plan = active_plan()
        publish_http(client, plan)
        sid = (
            client.post(
                "/api/hooks/trigger",
                json={"store_id": "fixture", "store_name": plan["store"], "checklist_id": plan["checklist"]},
            )
            .raise_for_status()
            .json()["session_id"]
        )
        browser, page, errors = launch(tools, client)
        page.get_by_role("link", name="闭店排班").click()
        page.get_by_role("button", name="核对关联").click()
        page.get_by_label("当前操作人").fill("核对员")
        page.get_by_label("关联已有任务").select_option(sid)
        page.get_by_role("button", name="确认关联").click()
        page.wait_for_url(f"**/session/{sid}")
        assert len(client.get("/api/sessions").json()) == 1
        # Same business, another inspection, identical test image. It should be
        # joined by content and checkpoint, not a filename or identity.
        other = (
            client.post("/api/sessions", json={"store_name": plan["store"], "checklist_id": plan["checklist"]})
            .raise_for_status()
            .json()["id"]
        )
        client.post(
            f"/api/sessions/{other}/capture",
            data={"checkpoint_id": "test_card", "source": "upload"},
            files={"file": ("old_upload.jpg", (ROOT / "data/samples/door_locked.jpg").read_bytes())},
        ).raise_for_status()
        page.get_by_label("使用样张").select_option("/samples/door_locked.jpg")
        page.get_by_role("button", name="人工确认通过").wait_for()
        assert page.get_by_role("button", name="还有 1 项待人工确认").is_disabled()
        page.get_by_role("button", name="人工确认通过").click()
        page.get_by_role("button", name="完成并生成台账").click()
        page.get_by_role("link", name="下载 PDF").wait_for()
        assert client.get(f"/api/sessions/{sid}/report.pdf").raise_for_status().content.startswith(b"%PDF")
        verified = client.get("/api/verify/" + sid).raise_for_status().json()
        assert verified["valid"] and verified["matches_session"] and verified["count"] == 1
        page.get_by_role("link", name="闭店排班").click()
        page.locator(".d-status.on_time").wait_for()
        page.get_by_text("含演示样张，不作现场证明").wait_for()
        page.get_by_role("button", name="需核对", exact=False).click()
        assert page.locator(".d-status.on_time").is_visible()
        page.get_by_role("button", name="两单留图比对").click()
        page.get_by_role("button", name="重算两单原件与证据链").click()
        page.get_by_text("本次：原件与封存记录一致 · 上次：链字段与原件相符，未封存或摘要不一致").wait_for()
        page.wait_for_function(
            "document.querySelectorAll('.d-pair img').length===2 && [...document.querySelectorAll('.d-pair img')].every(el=>el.naturalWidth>0)"
        )
        if os.getenv("DUTY_PAIR_SCREENSHOT"):
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=os.environ["DUTY_PAIR_SCREENSHOT"], full_page=True)
        # Isolated test DB only: an absent original must fail on request, not
        # silently reuse the prior result or change either session's status.
        with sqlite3.connect(tmp_path / "hub.db") as conn:
            conn.execute("UPDATE evidence SET image_path=? WHERE session_id=?", (str(tmp_path / "missing.jpg"), other))
        page.get_by_role("button", name="重算两单原件与证据链").click()
        page.get_by_text("本次：原件与封存记录一致 · 上次：原件或记录不匹配").wait_for()
        assert client.get("/api/sessions/" + other).json()["status"] == "open"
        assert not errors
        browser.close()
