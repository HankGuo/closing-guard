"""Event-triggered closing inspection hooks & pluggable alert notifiers.

Implements the smart-switch / door-sensor event-triggered architecture:
  POST /api/hooks/trigger  {"store_id": "s_001", "event": "lights_off", ...}
with a 5-minute idempotency window per (store_id, event) and pluggable webhook
notifications (Feishu / WeCom / generic JSON webhook / local audit log).
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx
from pydantic import BaseModel, Field

from . import db

IDEMPOTENCY_WINDOW_SEC = int(os.getenv("CG_HOOK_IDEMPOTENCY_SEC", "300"))

_recent_triggers: dict[tuple[str, str], dict[str, Any]] = {}
_hook_runs: list[dict[str, Any]] = []


class TriggerEventRequest(BaseModel):
    store_id: str = Field(min_length=1, max_length=64)
    store_name: str = Field(default="智能开关联动门店", max_length=80)
    checklist_id: str = "restaurant_full_3guan1bi"
    event: str = Field(default="lights_off", min_length=1, max_length=40)
    source: str = Field(default="smart_switch", max_length=40)
    operator: str = Field(default="自动触发巡检", max_length=40)
    notify_webhook_url: str | None = None


async def dispatch_alert(
    *,
    store_id: str,
    store_name: str,
    level: str,
    summary: str,
    webhook_url: str | None = None,
) -> dict[str, Any]:
    """Send an anomaly/trigger alert to Feishu/WeCom/generic webhook, falling back to log."""
    target = webhook_url or os.getenv("CG_ALERT_WEBHOOK_URL", "").strip()
    if not target:
        return {"channel": "local_log", "delivered": True, "summary": summary}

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
            "error": f"{type(exc).__name__}: {exc}",
        }


async def handle_trigger(req: TriggerEventRequest) -> dict[str, Any]:
    """Create or deduplicate an event-triggered closing inspection session."""
    now_mono = time.monotonic()
    dedup_key = (req.store_id.strip(), req.event.strip())
    prior = _recent_triggers.get(dedup_key)
    if prior and (now_mono - float(prior["mono"])) < IDEMPOTENCY_WINDOW_SEC:
        return {
            "deduplicated": True,
            "run_id": prior["run_id"],
            "session_id": prior["session_id"],
            "store_id": req.store_id,
            "event": req.event,
            "created_at": prior["created_at"],
            "notification": {"channel": "dedup_skip", "delivered": True},
        }

    session = db.create_session(req.store_name, req.checklist_id, req.operator)
    run_id = db.new_id("trig")
    created_at = db.now_iso()
    db.add_event(
        session["id"],
        "hook_trigger",
        {
            "run_id": run_id,
            "store_id": req.store_id,
            "event": req.event,
            "source": req.source,
        },
    )
    notif = await dispatch_alert(
        store_id=req.store_id,
        store_name=req.store_name,
        level="info",
        summary=f"收到闭店事件 `{req.event}`（来源：{req.source}），已开启核验会话 {session['id']}。",
        webhook_url=req.notify_webhook_url,
    )
    entry = {
        "deduplicated": False,
        "run_id": run_id,
        "session_id": session["id"],
        "store_id": req.store_id,
        "store_name": req.store_name,
        "checklist_id": req.checklist_id,
        "event": req.event,
        "source": req.source,
        "created_at": created_at,
        "notification": notif,
    }
    _recent_triggers[dedup_key] = {**entry, "mono": now_mono}
    _hook_runs.append(entry)
    return entry


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    return list(reversed(_hook_runs[-limit:]))


def reset_for_tests() -> None:
    _recent_triggers.clear()
    _hook_runs.clear()
