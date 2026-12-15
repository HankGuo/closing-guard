"""SQLite persistence for sessions and evidence.

The database is deliberately simple and local: one file under `runs/`.  It is
the audit log of the closing procedure, not a multi-tenant service.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

DB_PATH = Path(os.getenv("CG_DB_PATH", str(config.RUNS_DIR / "closing_guard.db")))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                store_name TEXT NOT NULL,
                checklist_id TEXT NOT NULL,
                operator TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                completed_at TEXT,
                chain_hash TEXT,
                report_path TEXT
            );

            CREATE TABLE IF NOT EXISTS evidence (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                checkpoint_id TEXT NOT NULL,
                image_path TEXT NOT NULL,
                image_sha256 TEXT NOT NULL,
                captured_at TEXT NOT NULL,
                source TEXT NOT NULL,
                quality_json TEXT,
                cv_json TEXT,
                vlm_json TEXT,
                ocr_json TEXT,
                verdict TEXT NOT NULL,
                confidence REAL NOT NULL,
                reason TEXT NOT NULL,
                human_action TEXT,
                human_note TEXT,
                chain_hash TEXT NOT NULL,
                prev_hash TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_evidence_session
                ON evidence(session_id, captured_at);

            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                ts TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload_json TEXT
            );

            CREATE TABLE IF NOT EXISTS hook_runs (
                run_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE CASCADE,
                store_id TEXT NOT NULL,
                event TEXT NOT NULL,
                source TEXT NOT NULL,
                received_at REAL NOT NULL,
                notification_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_hook_dedup
                ON hook_runs(store_id, event, received_at DESC);

            CREATE INDEX IF NOT EXISTS idx_sessions_status_created
                ON sessions(status, created_at, id);
            CREATE TABLE IF NOT EXISTS closing_duties (
                id TEXT PRIMARY KEY,
                store TEXT NOT NULL,
                checklist TEXT NOT NULL,
                responsible TEXT NOT NULL,
                zone TEXT NOT NULL,
                day TEXT NOT NULL,
                starts TEXT NOT NULL,
                due TEXT NOT NULL,
                planned TEXT NOT NULL,
                template TEXT NOT NULL,
                session_id TEXT UNIQUE REFERENCES sessions(id) ON DELETE RESTRICT,
                claimed_at TEXT, claimed_by TEXT,
                cancelled_at TEXT, cancelled_by TEXT, cancel_reason TEXT,
                reviewed_at TEXT, reviewed_by TEXT, review_note TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_duties_store
                ON closing_duties(store,checklist,starts);
            CREATE INDEX IF NOT EXISTS idx_duties_day
                ON closing_duties(day,store);
            CREATE INDEX IF NOT EXISTS idx_session_candidate
                ON sessions(store_name,checklist_id,created_at);
            CREATE INDEX IF NOT EXISTS idx_same_photo
                ON evidence(image_sha256,checkpoint_id);
            CREATE TABLE IF NOT EXISTS shift_handovers (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                sender TEXT NOT NULL,
                recipient TEXT NOT NULL,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL,
                issues_json TEXT NOT NULL,
                acknowledged_by TEXT,
                acknowledged_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_handovers_session ON shift_handovers(session_id);

            """
        )


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def _insert_session(
    conn: sqlite3.Connection, store_name: str, checklist_id: str, operator: str
) -> str:
    session_id = new_id("ses")
    ts = now_iso()
    conn.execute(
        "INSERT INTO sessions (id, store_name, checklist_id, operator, status, created_at)"
        " VALUES (?, ?, ?, ?, 'open', ?)",
        (session_id, store_name, checklist_id, operator, ts),
    )
    conn.execute(
        "INSERT INTO events (session_id, ts, kind, payload_json) VALUES (?, ?, ?, ?)",
        (session_id, ts, "session_created", json.dumps({"store_name": store_name})),
    )
    return session_id


def create_session(store_name: str, checklist_id: str, operator: str) -> dict[str, Any]:
    with get_conn() as conn:
        session_id = _insert_session(conn, store_name, checklist_id, operator)
    return get_session(session_id)  # type: ignore[return-value]


def register_hook(
    *, store_id: str, store_name: str, checklist_id: str, operator: str,
    event: str, source: str, window_secs: int,
) -> tuple[str, bool]:
    """Atomically reserve an event and its open session, even across processes."""
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = time.time()
        prior = conn.execute(
            "SELECT run_id FROM hook_runs WHERE store_id = ? AND event = ?"
            " AND received_at > ? AND received_at <= ? ORDER BY received_at DESC LIMIT 1",
            (store_id, event, now - window_secs, now),
        ).fetchone()
        if prior:
            return prior["run_id"], True

        session_id = _insert_session(conn, store_name, checklist_id, operator)
        run_id = new_id("trig")
        conn.execute(
            "INSERT INTO hook_runs (run_id, session_id, store_id, event, source, received_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, session_id, store_id, event, source, now),
        )
        payload = {"run_id": run_id, "store_id": store_id, "event": event, "source": source}
        conn.execute(
            "INSERT INTO events (session_id, ts, kind, payload_json) VALUES (?, ?, 'hook_trigger', ?)",
            (session_id, now_iso(), json.dumps(payload, ensure_ascii=False)),
        )
        return run_id, False


def save_hook_notification(run_id: str, notification: dict[str, Any]) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE hook_runs SET notification_json = ? WHERE run_id = ?",
            (json.dumps(notification, ensure_ascii=False), run_id),
        )


def hook_runs(limit: int = 20, *, run_id: str | None = None) -> list[dict[str, Any]]:
    """Return current session status, not the status when the hook was received."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT h.run_id, h.session_id, h.store_id, h.event, h.source, h.notification_json,
                   s.store_name, s.checklist_id, s.created_at, s.status AS session_status,
                   (SELECT count(*) FROM evidence WHERE session_id = s.id) AS capture_count
            FROM hook_runs AS h JOIN sessions AS s ON s.id = h.session_id
            WHERE (? IS NULL OR h.run_id = ?)
            ORDER BY h.received_at DESC, h.rowid DESC LIMIT ?
            """,
            (run_id, run_id, limit),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        raw = item.pop("notification_json")
        item["notification"] = json.loads(raw) if raw else {"channel": "pending", "delivered": False}
        item["deduplicated"] = False
        result.append(item)
    return result


def get_session(session_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return _row(row)


def list_sessions(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT s.*, h.event AS trigger_event FROM sessions s"
            " LEFT JOIN hook_runs h ON h.session_id = s.id"
            " ORDER BY s.created_at DESC, s.rowid DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def set_session_status(session_id: str, status: str, **fields: Any) -> None:
    allowed = {"completed_at", "chain_hash", "report_path"}
    sets = ["status = ?"]
    values: list[Any] = [status]
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key} = ?")
            values.append(value)
    values.append(session_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE sessions SET {', '.join(sets)} WHERE id = ?", values)


def add_event(session_id: str, kind: str, payload: dict[str, Any] | None = None) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO events (session_id, ts, kind, payload_json) VALUES (?, ?, ?, ?)",
            (session_id, now_iso(), kind, json.dumps(payload or {}, ensure_ascii=False)),
        )


def add_evidence(record: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        session = conn.execute("SELECT status FROM sessions WHERE id = ?", (record["session_id"],)).fetchone()
        if not session or session["status"] != "open":
            raise ValueError("session is not open")
        last = conn.execute(
            "SELECT chain_hash, captured_at FROM evidence WHERE session_id = ?"
            " ORDER BY captured_at DESC, rowid DESC LIMIT 1", (record["session_id"],),
        ).fetchone()
        if last and (last["chain_hash"] != record["prev_hash"] or last["captured_at"] > record["captured_at"]):
            raise ValueError("检查记录已有更新，请刷新后重拍")
        conn.execute(
            """
            INSERT INTO evidence (
                id, session_id, checkpoint_id, image_path, image_sha256,
                captured_at, source, quality_json, cv_json, vlm_json, ocr_json,
                verdict, confidence, reason, human_action, human_note,
                chain_hash, prev_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["session_id"],
                record["checkpoint_id"],
                record["image_path"],
                record["image_sha256"],
                record["captured_at"],
                record["source"],
                json.dumps(record.get("quality"), ensure_ascii=False) if record.get("quality") else None,
                json.dumps(record.get("cv"), ensure_ascii=False) if record.get("cv") else None,
                json.dumps(record.get("vlm"), ensure_ascii=False) if record.get("vlm") else None,
                json.dumps(record.get("ocr"), ensure_ascii=False) if record.get("ocr") else None,
                record["verdict"],
                record["confidence"],
                record["reason"],
                record.get("human_action"),
                record.get("human_note"),
                record["chain_hash"],
                record["prev_hash"],
            ),
        )
    return get_evidence(record["id"])  # type: ignore[return-value]


def get_evidence(evidence_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
    return _evidence_row(row)


def list_evidence(session_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM evidence WHERE session_id = ? ORDER BY captured_at ASC, rowid ASC",
            (session_id,),
        ).fetchall()
    return [_evidence_row(r) for r in rows if r]  # type: ignore[misc]


def latest_evidence(session_id: str, checkpoint_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM evidence WHERE session_id = ? AND checkpoint_id = ?"
            " ORDER BY captured_at DESC, rowid DESC LIMIT 1",
            (session_id, checkpoint_id),
        ).fetchone()
    return _evidence_row(row)


def set_human_action(evidence_id: str, action: str, note: str) -> None:
    with get_conn() as conn:
        changed = conn.execute(
            "UPDATE evidence SET human_action = ?, human_note = ? WHERE id = ?"
            " AND session_id IN (SELECT id FROM sessions WHERE status = 'open')"
            " AND (human_action IS NULL OR human_action != 'reject' OR ? = 'reject')",
            (action, note, evidence_id, action),
        )
        if not changed.rowcount:
            raise ValueError("已封存或已驳回，不能更改确认结果")


def update_evidence_chain(evidence_id: str, chain_hash: str, prev_hash: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE evidence SET chain_hash = ?, prev_hash = ? WHERE id = ?",
            (chain_hash, prev_hash, evidence_id),
        )


def _evidence_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if not row:
        return None
    data = dict(row)
    for key in ("quality_json", "cv_json", "vlm_json", "ocr_json"):
        raw = data.pop(key, None)
        out_key = key.replace("_json", "")
        data[out_key] = json.loads(raw) if raw else None
    return data
