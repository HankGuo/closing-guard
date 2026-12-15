"""A local plan-first ledger. A missing session is a real row, not a green dashboard.

All windows are fixed at publication; no scheduler or hardware callback is needed.
None of the routes below updates a verdict, confirms evidence or seals a session.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from yaml import YAMLError

from . import db
from .checklists import load_checklist

router = APIRouter(prefix="/api/duties", tags=["Closing plan"])
HOUR = timedelta(hours=1)
MAX_DAYS = 31
MAX_ROWS = 500


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Plan(Input):
    store: str = Field(min_length=1, max_length=80)
    checklist: str = Field(min_length=1, max_length=80)
    responsible: str = Field(min_length=1, max_length=40)
    zone: str = Field(min_length=1, max_length=64)
    first: date
    days: int = Field(ge=1, le=MAX_DAYS, strict=True)
    weekdays: list[Annotated[int, Field(ge=0, le=6, strict=True)]] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    end: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


class Publication(Input):
    plan: Plan
    fingerprint: str = Field(pattern="^[a-f0-9]{64}$")


class Claim(Input):
    operator: str = Field(min_length=1, max_length=40)
    existing: str | None = Field(default=None, min_length=1, max_length=40)


class Note(Input):
    author: str = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=1, max_length=300)


def stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def wall_in_utc(day: date, clock: time, zone: ZoneInfo) -> datetime:
    """Reject non-existent and ambiguous wall times instead of silently picking a fold."""
    naive = datetime.combine(day, clock)
    variants = {naive.replace(tzinfo=zone, fold=i).astimezone(timezone.utc) for i in (0, 1)}
    valid = [v for v in variants if v.astimezone(zone).replace(tzinfo=None) == naive]
    if len(valid) != 1:
        raise HTTPException(422, f"{naive:%Y-%m-%d %H:%M} 存在夏令时歧义或跳时，请换一个时间")
    return valid[0]


def windows(plan: Plan, now: datetime) -> list[dict[str, str]]:
    try:
        zone = ZoneInfo(plan.zone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise HTTPException(422, "找不到该 IANA 时区，请确认系统时区数据") from exc
    start, end = time.fromisoformat(plan.start), time.fromisoformat(plan.end)
    today = now.astimezone(zone).date()
    if start == end or not today - timedelta(days=1) <= plan.first <= today + timedelta(days=365):
        raise HTTPException(422, "请选择最近的营业日与不同的起止时间")
    slots = []
    for offset in range(plan.days):
        day = plan.first + timedelta(days=offset)
        if day.weekday() not in plan.weekdays:
            continue
        begin = wall_in_utc(day, start, zone)
        due = wall_in_utc(day + timedelta(days=int(end < start)), end, zone)
        if not begin < due <= begin + 16 * HOUR:
            raise HTTPException(422, "每班时长须大于 0 且不超过 16 小时")
        if due <= now:
            raise HTTPException(422, f"{day} 已截止，不能追填计划；请调整首日")
        slots.append({"day": day.isoformat(), "starts": stamp(begin), "due": stamp(due)})
    if not slots:
        raise HTTPException(422, "所选营业日内没有匹配的星期")
    return slots


def digest(item: Any) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def template_key(checklist: str) -> str | None:
    try:
        cfg = load_checklist(checklist)
    except (ValueError, OSError, YAMLError):
        return None
    if cfg.id != checklist or not cfg.checkpoints or len({c.id for c in cfg.checkpoints}) != len(cfg.checkpoints):
        return None
    return digest(cfg.model_dump(mode="json"))


def prepare(conn: sqlite3.Connection, plan: Plan, now: datetime) -> dict[str, Any]:
    key = template_key(plan.checklist)
    if key is None:
        raise HTTPException(409, "请使用有效且非空的检查表")
    slots = windows(plan, now)
    existing = conn.execute(
        "SELECT starts,due FROM closing_duties WHERE store=? AND checklist=? AND cancelled_at IS NULL"
        " AND due>? AND starts<?",
        (plan.store, plan.checklist, slots[0]["starts"], slots[-1]["due"]),
    ).fetchall()
    for slot in slots:
        if any(row["starts"] < slot["due"] and row["due"] > slot["starts"] for row in existing):
            raise HTTPException(409, f"{slot['day']} 同店同检查表与已有班次重叠，整批未写入")
    return {
        "fingerprint": digest([plan.model_dump(mode="json"), key, slots]),
        "windows": slots,
        "template": key,
    }


@router.post("/preview")
def preview(plan: Plan):
    with db.get_conn() as conn:
        return prepare(conn, plan, datetime.fromisoformat(db.now_iso()))


@router.post("/publish", status_code=201)
def publish(data: Publication):
    plan = data.plan
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = db.now_iso()
        result = prepare(conn, plan, datetime.fromisoformat(now))
        if result["fingerprint"] != data.fingerprint:
            raise HTTPException(409, "预览或检查表已改变，请重新预览")
        ids = []
        for w in result["windows"]:
            key = db.new_id("duty")
            conn.execute(
                "INSERT INTO closing_duties (id,store,checklist,responsible,zone,day,starts,due,planned,template)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    plan.store,
                    plan.checklist,
                    plan.responsible,
                    plan.zone,
                    w["day"],
                    w["starts"],
                    w["due"],
                    now,
                    result["template"],
                ),
            )
            ids.append(key)
        return {"ids": ids}


def get_slot(conn: sqlite3.Connection, key: str):
    slot = conn.execute("SELECT * FROM closing_duties WHERE id=?", (key,)).fetchone()
    if not slot:
        raise HTTPException(404, "未找到排班")
    return slot


def cutoff(conn: sqlite3.Connection, slot: sqlite3.Row) -> str:
    """Late remediation must never consume the next duty's inspection."""
    next_start = conn.execute(
        "SELECT MIN(starts) FROM closing_duties WHERE store=? AND checklist=? AND starts>=? AND cancelled_at IS NULL",
        (slot["store"], slot["checklist"], slot["due"]),
    ).fetchone()[0]
    limit = stamp(datetime.fromisoformat(slot["due"]) + 6 * HOUR)
    return min(limit, next_start) if next_start else limit


def candidates(conn: sqlite3.Connection, slot: sqlite3.Row):
    # A live hook or ad-hoc check might already exist. Never create a competing check by default.
    return conn.execute(
        """SELECT s.id, s.created_at, s.status, h.event
           FROM sessions s LEFT JOIN hook_runs h ON h.session_id=s.id
           LEFT JOIN closing_duties d ON d.session_id=s.id
           WHERE d.id IS NULL AND s.store_name=? AND s.checklist_id=? AND s.created_at>=? AND s.created_at<?
           ORDER BY s.created_at DESC,s.id LIMIT 51""",
        (slot["store"], slot["checklist"], max(slot["starts"], slot["planned"]), slot["due"]),
    ).fetchall()


@router.get("/{key}/options")
def options(key: str):
    with db.get_conn() as conn:
        conn.execute("BEGIN")
        slot = get_slot(conn, key)
        if slot["session_id"] or slot["cancelled_at"]:
            raise HTTPException(409, "班次已关联或取消，请刷新")
        found = candidates(conn, slot)
        return {"checks": [dict(r) for r in found[:50]], "more": len(found) > 50, "late_until": cutoff(conn, slot)}


@router.get("/{key}/repeats")
def repeats(key: str):
    """Latest previous exact match per capture. No original path, image bytes, names or notes."""
    with db.get_conn() as conn:
        conn.execute("BEGIN")
        slot = get_slot(conn, key)
        if not slot["session_id"]:
            raise HTTPException(409, "未关联任务，没有可核对的留图")
        matches = conn.execute(
            """SELECT e.checkpoint_id, e.image_sha256, e.id, e.session_id, e.captured_at,
                     other.id prior_id, other.session_id prior_session_id, other.captured_at prior_captured_at
               FROM evidence e JOIN evidence other ON other.rowid=(
                   SELECT a.rowid FROM evidence a JOIN sessions p ON a.session_id=p.id
                   WHERE a.image_sha256=e.image_sha256 AND a.session_id!=e.session_id
                     AND a.checkpoint_id=e.checkpoint_id AND p.store_name=? AND p.checklist_id=?
                     AND a.rowid < e.rowid ORDER BY a.rowid DESC LIMIT 1)
               WHERE e.session_id=? ORDER BY e.rowid DESC LIMIT 21""",
            (slot["store"], slot["checklist"], slot["session_id"]),
        ).fetchall()
    return {"matches": [dict(r) for r in matches[:20]], "more": len(matches) > 20}


@router.post("/{key}/claim")
def claim(key: str, data: Claim):
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = db.now_iso()
        slot = get_slot(conn, key)
        if slot["session_id"]:
            if slot["claimed_by"] == data.operator and (not data.existing or data.existing == slot["session_id"]):
                return {"session": slot["session_id"], "reused": True}
            raise HTTPException(409, "已被其他人接手，请刷新")
        if slot["cancelled_at"] or now < slot["starts"]:
            raise HTTPException(409, "班次已取消或尚未开始")
        if template_key(slot["checklist"]) != slot["template"]:
            raise HTTPException(409, "检查表缺失或已变化，请核实原模板，不自动套用新标准")
        available = candidates(conn, slot)
        if data.existing:
            if not any(r["id"] == data.existing for r in available):
                raise HTTPException(409, "只能关联本店本检查表、计划发布后且在班次内开始的未关联任务")
            sid = data.existing
        else:
            if available:
                raise HTTPException(409, "已有待核对的同班任务，请先核对并关联，避免重复创建")
            if now >= cutoff(conn, slot):
                raise HTTPException(409, "已过补查窗口，只可记录复盘，不得补签")
            sid = db._insert_session(conn, slot["store"], slot["checklist"], data.operator)
        conn.execute(
            "UPDATE closing_duties SET session_id=?,claimed_at=?,claimed_by=? WHERE id=?",
            (sid, now, data.operator, key),
        )
        conn.execute(
            "INSERT INTO events (session_id,ts,kind,payload_json) VALUES(?,?,'plan_link',?)",
            (sid, now, json.dumps({"duty": key, "existing": bool(data.existing)})),
        )
        return {"session": sid, "reused": bool(data.existing)}


@router.post("/{key}/cancel")
def cancel(key: str, data: Note):
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = db.now_iso()
        slot = get_slot(conn, key)
        if slot["cancelled_at"] or slot["session_id"] or now >= slot["starts"]:
            raise HTTPException(409, "仅可取消尚未进入时间窗的班次")
        conn.execute(
            "UPDATE closing_duties SET cancelled_at=?,cancelled_by=?,cancel_reason=? WHERE id=?",
            (now, data.author, data.reason, key),
        )
        return {"cancelled": True}


@router.post("/{key}/review")
def review(key: str, data: Note):
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        slot = get_slot(conn, key)
        now = db.now_iso()
        if now < slot["due"] or slot["cancelled_at"] or slot["reviewed_at"]:
            raise HTTPException(409, "仅可为已到期、未取消的班次记录一次复盘")
        conn.execute(
            "UPDATE closing_duties SET reviewed_at=?,reviewed_by=?,review_note=? WHERE id=?",
            (now, data.author, data.reason, key),
        )
        return {"recorded": True}


def timing(item: dict[str, Any], now: str) -> str:
    if item["cancelled_at"]:
        return "cancelled"
    if not item["session_id"]:
        if now < item["starts"]:
            return "planned"
        return "missing" if now >= item["due"] else "due"
    if item["session_status"] == "completed":
        finished = item["completed_at"]
        if (
            not finished
            or not item["chain_hash"]
            or not item["captures"]
            or finished < item["created_at"]
            or finished > now
        ):
            return "unknown"
        return "on_time" if finished <= item["due"] else "late"
    if item["session_status"] != "open":
        return "unknown"
    return "overdue" if now >= item["due"] else "started"


# Indexed by session, SHA and store. No image bytes, personal notes or model
# outputs need to be loaded to compare identical normalized photos.
QUERY = """
SELECT d.*, s.status session_status, s.created_at, s.completed_at, s.chain_hash,
    (SELECT count(*) FROM evidence e WHERE e.session_id=d.session_id) captures,
    (d.session_id IS NULL AND d.cancelled_at IS NULL AND EXISTS(
        SELECT 1 FROM sessions candidate LEFT JOIN closing_duties linked ON linked.session_id=candidate.id
        WHERE candidate.store_name=d.store AND candidate.checklist_id=d.checklist
          AND candidate.created_at>=MAX(d.starts,d.planned) AND candidate.created_at<d.due
          AND linked.id IS NULL)) unlinked,
    EXISTS(SELECT 1 FROM evidence e WHERE e.session_id=d.session_id AND e.source='sample') sampled,
    EXISTS(SELECT 1 FROM evidence e WHERE e.session_id=d.session_id AND EXISTS(
        SELECT 1 FROM evidence other JOIN sessions prior ON prior.id=other.session_id
        WHERE other.image_sha256=e.image_sha256 AND other.session_id!=e.session_id
          AND other.checkpoint_id=e.checkpoint_id AND prior.store_name=d.store
          AND prior.checklist_id=d.checklist AND other.rowid < e.rowid)) repeated,
    (SELECT h.acknowledged_at IS NULL FROM shift_handovers h
      WHERE h.session_id=s.id ORDER BY h.rowid DESC LIMIT 1) waiting
FROM closing_duties d LEFT JOIN sessions s ON d.session_id=s.id
WHERE d.day>=? AND d.day<? AND (? IS NULL OR d.store=?)
ORDER BY d.due, d.store, d.id LIMIT ?
"""


def summarize(rows: list[dict[str, Any]], now: str):
    due = [r for r in rows if r["due"] <= now and r["state"] != "cancelled"]
    return {
        "planned": sum(r["state"] != "cancelled" for r in rows),
        "due": len(due),
        "on_time": sum(r["state"] == "on_time" for r in due),
        "not_linked_at_deadline": sum(not r["claimed_at"] or r["claimed_at"] >= r["due"] for r in due),
        "late": sum(r["state"] == "late" for r in due),
        "missing": sum(r["state"] == "missing" for r in due),
        "overdue": sum(r["state"] == "overdue" for r in due),
        "unknown": sum(r["state"] == "unknown" for r in due),
        "waiting": sum(bool(r["waiting"]) for r in rows),
        "flagged": sum(
            bool(r["sampled"] or r["repeated"] or r["changed_template"]) for r in rows if r["state"] != "cancelled"
        ),
    }


@router.get("")
def board(
    start: date | None = None,
    days: int = Query(default=14, ge=1, le=MAX_DAYS),
    store: str | None = Query(default=None, max_length=80),
):
    now = db.now_iso()
    if start is None:
        start = datetime.fromisoformat(now).date() - timedelta(days=7)
    if not 1970 <= start.year <= 9998:
        raise HTTPException(422, "不支持的营业日")
    end = start + timedelta(days=days)
    with db.get_conn() as conn:
        rows = [dict(r) for r in conn.execute(QUERY, (start.isoformat(), end.isoformat(), store, store, MAX_ROWS + 1))]
    if len(rows) > MAX_ROWS:
        raise HTTPException(422, "超过 500 班，请缩短日期范围或指定门店，未按局部数据汇总")
    versions = {}
    for r in rows:
        k = r["checklist"]
        if k not in versions:
            versions[k] = template_key(k)
        r["changed_template"] = r["template"] != versions[k]
        r["state"] = timing(r, now)
        r["at_due"] = now >= r["due"]
        r.pop("chain_hash")
        r.pop("template")
    return {"as_of": now, "start": start.isoformat(), "days": days, "summary": summarize(rows, now), "rows": rows}
