"""Event-triggered closing inspection hooks & pluggable alert notifiers.

Implements the smart-switch / door-sensor event-triggered architecture:
  POST /api/hooks/trigger  {"store_id": "s_001", "event": "lights_off", ...}
with a 5-minute idempotency window per (store_id, event) and pluggable webhook
notifications (Feishu / WeCom / generic JSON webhook / local audit log).
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from . import db
from .checklists import load_checklist

IDEMPOTENCY_WINDOW_SEC = int(os.getenv("CG_HOOK_IDEMPOTENCY_SEC", "300"))


class TriggerEventRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    store_id: str = Field(min_length=1, max_length=64)
    store_name: str = Field(default="智能开关联动门店", max_length=80)
    checklist_id: str = "restaurant_full_3guan1bi"
    event: str = Field(default="lights_off", min_length=1, max_length=40)
    source: str = Field(default="smart_switch", max_length=40)
    operator: str = Field(default="事件触发（未登记姓名）", max_length=40)
    # Legacy field: accept only the exact target already selected by the operator.
    notify_webhook_url: str | None = Field(default=None, repr=False)


async def dispatch_alert(
    *,
    store_id: str,
    store_name: str,
    level: str,
    summary: str,
) -> dict[str, Any]:
    """Send an anomaly/trigger alert to Feishu/WeCom/generic webhook, falling back to log."""
    target = os.getenv("CG_ALERT_WEBHOOK_URL", "").strip()
    if not target:
        return {"channel": "local_log", "delivered": False, "summary": summary}

    if "feishu.cn" in target or "larksuite.com" in target:
        body: dict[str, Any] = {
            "msg_type": "text",
            "content": {"text": f"[打烊 Closing Guard · {level.upper()}] {store_name} ({store_id})\n{summary}"},
        }
    elif "weixin.qq.com" in target:
        body = {
            "msgtype": "text",
            "text": {"content": f"[打烊 Closing Guard · {level.upper()}] {store_name} ({store_id})\n{summary}"},
        }
    else:
        body = {
            "store_id": store_id,
            "store_name": store_name,
            "level": level,
            "summary": summary,
            "ts": db.now_iso(),
        }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(target, json=body)
            return {
                "channel": "webhook",
                "delivered": 200 <= resp.status_code < 300,
                "status_code": resp.status_code,
            }
    except Exception as exc:  # noqa: BLE001
        return {
            "channel": "webhook_fallback_log",
            "delivered": False,
            "error": type(exc).__name__,  # URLs may contain credentials.
        }


async def handle_trigger(req: TriggerEventRequest) -> dict[str, Any]:
    """Create or deduplicate an event-triggered closing inspection session."""
    if req.notify_webhook_url and req.notify_webhook_url != os.getenv("CG_ALERT_WEBHOOK_URL", "").strip():
        raise ValueError("Configure the notification target on the server (CG_ALERT_WEBHOOK_URL).")
    checklist = load_checklist(req.checklist_id)
    if not checklist.checkpoints:
        raise ValueError("checklist has no checkpoints")

    run_id, duplicate = db.register_hook(
        store_id=req.store_id, store_name=req.store_name, event=req.event,
        source=req.source, checklist_id=req.checklist_id, operator=req.operator,
        window_secs=IDEMPOTENCY_WINDOW_SEC,
    )
    entry = db.hook_runs(run_id=run_id)[0]
    if duplicate:
        entry["deduplicated"] = True
        return entry

    # Never keep the SQLite writer lock across a network call. If the process
    # stops here, the run stays visible with a pending notification, not success.
    notif = await dispatch_alert(
        store_id=req.store_id,
        store_name=req.store_name,
        level="info",
        summary=(
            f"收到闭店事件 {req.event}（来源：{req.source}），已创建待办 {entry['session_id']}。"
            "请现场拍照并复核；收到事件不代表检查通过。"
        ),
    )
    db.save_hook_notification(run_id, notif)
    return db.hook_runs(run_id=run_id)[0]


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    return db.hook_runs(limit)
