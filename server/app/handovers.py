"""Hub-only shift handovers; acknowledgment never reviews or seals evidence."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from yaml import YAMLError

from . import agent, config, db
from .checklists import load_checklist
from .schemas import ChecklistConfig

router = APIRouter(prefix="/api", tags=["shift handovers"])


class Issue(BaseModel):
    checkpoint_id: str
    name: str
    critical: bool
    next_action: Literal["capture", "retake", "review"]
    reason: str
    evidence_id: str | None = None
    captured_at: str | None = None


class SessionIssues(BaseModel):
    session_id: str
    store_name: str
    checklist_name: str
    created_at: str
    session_status: str
    issues: list[Issue]
    configuration_missing: bool = False
    latest_recipient: str | None = None
    waiting_ack: bool = False
    revision: str = ""


class ShiftHandover(BaseModel):
    id: str
    sender: str
    recipient: str
    note: str
    created_at: str
    issues: list[Issue]
    acknowledged_by: str | None
    acknowledged_at: str | None


class Board(BaseModel):
    sessions: list[SessionIssues]
    has_next: bool


class Detail(BaseModel):
    current: SessionIssues
    history: list[ShiftHandover]


class HandoverRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    sender: str = Field(min_length=1, max_length=60)
    recipient: str = Field(min_length=1, max_length=60)
    note: str = Field(min_length=1, max_length=600)
    previous_handover_id: str | None = Field(default=None, max_length=40)


class AckRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    acknowledged_by: str = Field(min_length=1, max_length=60)


def _get_session_row(conn: sqlite3.Connection, session_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "检查任务不存在")
    return row


def _latest(conn: sqlite3.Connection, session_id: str, limit: int = 1) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM shift_handovers WHERE session_id = ? ORDER BY rowid DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()


def _record(row: sqlite3.Row) -> ShiftHandover:
    data = dict(row)
    data["issues"] = json.loads(data.pop("issues_json"))
    return ShiftHandover.model_validate(data)


def _issues(conn: sqlite3.Connection, session: sqlite3.Row, latest: sqlite3.Row | None) -> SessionIssues:
    return _snapshot(conn, [session], {session["id"]: latest})[0]


def _snapshot(
    conn: sqlite3.Connection, sessions: list[sqlite3.Row], handovers: dict[str, sqlite3.Row | None] | None = None,
) -> list[SessionIssues]:
    """One bounded snapshot under the caller's transaction; no cross-request cache."""
    if not sessions:
        return []
    ids = [row["id"] for row in sessions]
    bind = ",".join("?" for _ in ids)
    if handovers is None:
        rows = conn.execute(
            f"""SELECT id, session_id, recipient, acknowledged_at FROM shift_handovers
                WHERE rowid IN (
                    SELECT MAX(rowid) FROM shift_handovers WHERE session_id IN ({bind}) GROUP BY session_id
                )""",
            ids,
        )
        handovers = {r["session_id"]: r for r in rows}
    evidence = {sid: {} for sid in ids}
    rows = conn.execute(
        f"""SELECT * FROM (
            SELECT id,session_id,checkpoint_id,captured_at,quality_json,human_action,verdict,image_path,
                   row_number() OVER (
                       PARTITION BY session_id, checkpoint_id ORDER BY captured_at DESC, rowid DESC
                   ) AS rank
            FROM evidence WHERE session_id IN ({bind})
        ) WHERE rank = 1""",
        ids,
    )
    for row in rows:
        evidence[row["session_id"]][row["checkpoint_id"]] = db._evidence_row(row)
    configs: dict[str, ChecklistConfig | None] = {}
    result = []
    for session in sessions:
        key, sid = session["checklist_id"], session["id"]
        if key not in configs:
            try:
                configs[key] = load_checklist(key)
            except (OSError, ValueError, YAMLError):
                configs[key] = None
        latest = handovers.get(sid)
        current = _project(session, latest, configs[key], evidence[sid])
        # A change detector, not a signature. Include completed checkpoints too.
        token = [current.model_dump(), key, latest["id"] if latest else None,
                 sorted((k, v["id"], v["human_action"], v["verdict"]) for k, v in evidence[sid].items())]
        current.revision = hashlib.sha256(json.dumps(token, sort_keys=True).encode()).hexdigest()
        result.append(current)
    return result


def _project(
    session: sqlite3.Row, latest: sqlite3.Row | None, checklist: ChecklistConfig | None, evidence: dict,
) -> SessionIssues:
    out = SessionIssues(
        session_id=session["id"], store_name=session["store_name"],
        checklist_name=session["checklist_id"], created_at=session["created_at"],
        session_status=session["status"], issues=[],
        latest_recipient=latest["recipient"] if latest else None,
        waiting_ack=bool(latest and not latest["acknowledged_at"] and session["status"] == "open"),
    )
    if not checklist or not checklist.checkpoints:
        out.configuration_missing = True
        return out
    out.checklist_name = checklist.name
    if session["status"] != "open":
        return out
    for cp in checklist.checkpoints:
        latest_image = evidence.get(cp.id)
        blocker = agent.checkpoint_blocker(cp, latest_image)
        photo_present = False
        if latest_image:
            path = Path(latest_image["image_path"])
            if not path.is_absolute():
                path = config.RUNS_DIR / path
            photo_present = path.is_file()
            if not photo_present:
                blocker = "retake", "照片文件缺失，请先联系管理员核查存档"
        if blocker:
            out.issues.append(Issue(
                checkpoint_id=cp.id, name=cp.name, critical=cp.critical,
                next_action=blocker[0], reason=blocker[1],
                evidence_id=latest_image["id"] if latest_image and photo_present else None,
                captured_at=latest_image["captured_at"] if latest_image else None,
            ))
    return out


@router.get("/handovers", response_model=Board)
def board(
    offset: int = Query(0, ge=0, le=1_000_000),
    limit: int = Query(20, ge=1, le=50),
) -> Board:
    with db.get_conn() as conn:
        conn.execute("BEGIN")
        rows = conn.execute(
            "SELECT * FROM sessions WHERE status='open' ORDER BY created_at, id LIMIT ? OFFSET ?",
            (limit + 1, offset),
        ).fetchall()
        sessions = _snapshot(conn, rows[:limit])
    return Board(sessions=sessions, has_next=len(rows) > limit)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=64)
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class BatchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    sender: str = Field(min_length=1, max_length=60)
    recipient: str = Field(min_length=1, max_length=60)
    note: str = Field(min_length=1, max_length=600)
    items: list[Selection] = Field(min_length=1, max_length=20)


class BatchResult(BaseModel):
    assigned: int


def _insert(conn: sqlite3.Connection, session: SessionIssues, payload: HandoverRequest | BatchRequest) -> None:
    snapshot = [issue.model_dump(mode="json") for issue in session.issues]
    conn.execute(
        "INSERT INTO shift_handovers (id, session_id, sender, recipient, note, created_at, issues_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (db.new_id("hand"), session.session_id, payload.sender, payload.recipient, payload.note,
         db.now_iso(), json.dumps(snapshot, ensure_ascii=False)),
    )


@router.post("/handovers/assign", response_model=BatchResult, status_code=201)
def assign(payload: BatchRequest) -> BatchResult:
    """Record first handovers atomically; never overwrite a previous assignment."""
    ids = {item.session_id: item.revision for item in payload.items}
    if len(ids) != len(payload.items) or payload.sender.casefold() == payload.recipient.casefold():
        raise HTTPException(422, "请勿重复选择巡检，交班人与接手人须不同")
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        bind = ",".join("?" for _ in ids)
        rows = conn.execute(f"SELECT * FROM sessions WHERE id IN ({bind})", list(ids)).fetchall()
        if len(rows) != len(ids) or len({row["store_name"] for row in rows}) != 1:
            raise HTTPException(409, "请只选同一门店的在库巡检，刷新后重试")
        sessions = _snapshot(conn, rows)
        for session in sessions:
            if (session.session_status != "open" or session.latest_recipient is not None
                    or not session.issues or session.configuration_missing
                    or session.revision != ids[session.session_id]):
                raise HTTPException(409, "巡检或交接已变化，本批未写入。请刷新后重新选择")
        for session in sessions:
            _insert(conn, session, payload)
    return BatchResult(assigned=len(sessions))


@router.get("/sessions/{session_id}/handover", response_model=Detail)
def detail(session_id: str) -> Detail:
    with db.get_conn() as conn:
        conn.execute("BEGIN")
        session = _get_session_row(conn, session_id)
        records = _latest(conn, session_id, 10)
        return Detail(
            current=_issues(conn, session, records[0] if records else None),
            history=[_record(row) for row in records],
        )


@router.post("/sessions/{session_id}/handover", response_model=ShiftHandover, status_code=201)
def create(session_id: str, payload: HandoverRequest) -> ShiftHandover:
    if payload.sender.casefold() == payload.recipient.casefold():
        raise HTTPException(422, "请分别填写交班人和接手人")
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        session = _get_session_row(conn, session_id)
        if session["status"] != "open":
            raise HTTPException(409, "此检查已结束")
        records = _latest(conn, session_id)
        latest = records[0] if records else None
        if (latest["id"] if latest else None) != payload.previous_handover_id:
            raise HTTPException(409, "已有更新的交接记录，请刷新后重试")
        current = _issues(conn, session, latest)
        _insert(conn, current, payload)
        return _record(_latest(conn, session_id)[0])


@router.post("/sessions/{session_id}/handover/{handover_id}/ack", response_model=ShiftHandover)
def acknowledge(session_id: str, handover_id: str, payload: AckRequest) -> ShiftHandover:
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        session = _get_session_row(conn, session_id)
        rows = _latest(conn, session_id)
        if not rows or rows[0]["id"] != handover_id:
            raise HTTPException(409, "这不是当前交接，请刷新")
        row = rows[0]
        if row["recipient"].casefold() != payload.acknowledged_by.casefold():
            raise HTTPException(422, "接手姓名须与交接记录一致")
        if row["acknowledged_at"]:
            return _record(row)
        if session["status"] != "open":
            raise HTTPException(409, "此检查已结束")
        conn.execute(
            "UPDATE shift_handovers SET acknowledged_by = ?, acknowledged_at = ? WHERE id = ?",
            (row["recipient"], db.now_iso(), handover_id),
        )
        return _record(_latest(conn, session_id)[0])
