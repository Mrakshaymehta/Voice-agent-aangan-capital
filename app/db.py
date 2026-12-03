"""Thin SQLite data-access layer for the call log / dashboard.

Deliberately dependency-free (stdlib sqlite3). Rows come back as dicts. Every
call the agent handles — browser, web-call or phone — is written here so the
dashboard can show customers, transcripts, slots and outcomes after the fact.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from . import config

_SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"

_JSON_FIELDS = {"decision", "slots"}


def connect() -> sqlite3.Connection:
    Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(_SCHEMA.read_text())
        conn.commit()
    finally:
        conn.close()


def _dict(row: Optional[sqlite3.Row]) -> Optional[dict]:
    return dict(row) if row is not None else None


def query(sql: str, params: tuple = ()) -> list[dict]:
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def query_one(sql: str, params: tuple = ()) -> Optional[dict]:
    conn = connect()
    try:
        return _dict(conn.execute(sql, params).fetchone())
    finally:
        conn.close()


def execute(sql: str, params: tuple = ()) -> int:
    conn = connect()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
def create_customer(name: str, phone: str | None = None, language: str = "English",
                    city: str | None = None, source: str = "studio") -> int:
    return execute(
        "INSERT INTO customers (name, phone, language, city, source) VALUES (?, ?, ?, ?, ?)",
        (name or "Customer", phone, language, city, source),
    )


def get_customer(cid: int) -> Optional[dict]:
    return query_one("SELECT * FROM customers WHERE id = ?", (cid,))


def find_customer_by_phone(phone: str) -> Optional[dict]:
    if not phone:
        return None
    return query_one("SELECT * FROM customers WHERE phone = ? ORDER BY id DESC LIMIT 1", (phone,))


def find_or_create_customer(name: str, phone: str | None, language: str,
                            city: str | None = None, source: str = "studio") -> int:
    existing = find_customer_by_phone(phone) if phone else None
    if existing:
        return existing["id"]
    return create_customer(name, phone, language, city, source)


def list_customers(limit: int = 200) -> list[dict]:
    return query(
        "SELECT c.*, COUNT(k.id) AS calls, MAX(k.started_at) AS last_call "
        "FROM customers c LEFT JOIN calls k ON k.customer_id = c.id "
        "GROUP BY c.id ORDER BY c.id DESC LIMIT ?",
        (limit,),
    )


# ---------------------------------------------------------------------------
# Calls
# ---------------------------------------------------------------------------
def create_call(customer_id: int | None, customer_name: str, phone: str | None = None,
                language: str = "English", channel: str = "studio",
                provider_call_id: str | None = None) -> int:
    return execute(
        "INSERT INTO calls (customer_id, customer_name, phone, language, channel, "
        "provider_call_id) VALUES (?, ?, ?, ?, ?, ?)",
        (customer_id, customer_name, phone, language, channel, provider_call_id),
    )


def update_call(call_id: int, **fields: Any) -> None:
    if not fields:
        return
    clean: dict[str, Any] = {}
    for k, v in fields.items():
        if k in _JSON_FIELDS and v is not None and not isinstance(v, str):
            v = json.dumps(v, ensure_ascii=False, default=str)
        clean[k] = v
    cols = ", ".join(f"{k} = ?" for k in clean)
    execute(f"UPDATE calls SET {cols} WHERE id = ?", (*clean.values(), call_id))


def get_call(call_id: int) -> Optional[dict]:
    row = query_one(
        "SELECT k.*, c.city AS customer_city, c.source AS customer_source "
        "FROM calls k LEFT JOIN customers c ON c.id = k.customer_id WHERE k.id = ?",
        (call_id,),
    )
    return _hydrate(row) if row else None


def get_call_by_provider(provider_id: str) -> Optional[dict]:
    if not provider_id:
        return None
    return query_one("SELECT * FROM calls WHERE provider_call_id = ? ORDER BY id DESC LIMIT 1",
                     (provider_id,))


def list_calls(status: str | None = None, outcome: str | None = None,
               language: str | None = None, channel: str | None = None,
               q: str | None = None, limit: int = 200) -> list[dict]:
    where, params = [], []
    if status:
        where.append("status = ?")
        params.append(status)
    if outcome:
        where.append("outcome = ?")
        params.append(outcome)
    if language:
        where.append("language = ?")
        params.append(language)
    if channel:
        where.append("channel = ?")
        params.append(channel)
    if q:
        where.append("(customer_name LIKE ? OR phone LIKE ? OR reason_code LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = query(
        f"SELECT id, customer_id, customer_name, phone, language, channel, status, outcome, "
        f"reason_code, started_at, ended_at, duration, recording_url, "
        f"CASE WHEN transcript IS NULL THEN 0 ELSE 1 END AS has_transcript "
        f"FROM calls {clause} ORDER BY id DESC LIMIT ?",
        (*params, limit),
    )
    return rows


def add_turn(call_id: int, role: str, text: str) -> int:
    return execute("INSERT INTO turns (call_id, role, text) VALUES (?, ?, ?)",
                   (call_id, role, text))


def list_turns(call_id: int) -> list[dict]:
    return query("SELECT id, role, text, at FROM turns WHERE call_id = ? ORDER BY id",
                 (call_id,))


def call_detail(call_id: int) -> Optional[dict]:
    call = get_call(call_id)
    if not call:
        return None
    call["turns"] = list_turns(call_id)
    return call


def transcript_text(call_id: int) -> str:
    rows = list_turns(call_id)
    labels = {"agent": "Agent", "customer": "Customer", "system": "System"}
    return "\n".join(f"{labels.get(r['role'], r['role'])}: {r['text']}" for r in rows)


def finalize_call(call_id: int, outcome: str | None = None, reason_code: str | None = None,
                  decision: dict | None = None, slots: dict | None = None,
                  status: str = "completed") -> None:
    row = get_call(call_id) or {}
    fields: dict[str, Any] = {"status": status, "ended_at": row.get("ended_at") or _now()}
    if outcome:
        fields["outcome"] = outcome
    if reason_code:
        fields["reason_code"] = reason_code
    if decision is not None:
        fields["decision"] = decision
    if slots is not None:
        fields["slots"] = slots
    started = row.get("started_at")
    if started:
        fields["duration"] = _seconds_since(started)
    tr = transcript_text(call_id)
    if tr:
        fields["transcript"] = tr
    update_call(call_id, **fields)


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------
def stats() -> dict:
    def n(sql: str, p: tuple = ()) -> int:
        r = query_one(sql, p)
        return list(r.values())[0] if r else 0

    by_outcome = query(
        "SELECT COALESCE(outcome, 'in_progress') AS outcome, COUNT(*) c "
        "FROM calls GROUP BY COALESCE(outcome, 'in_progress')")
    by_language = query("SELECT language, COUNT(*) c FROM calls GROUP BY language")
    by_channel = query("SELECT channel, COUNT(*) c FROM calls GROUP BY channel")
    durations = query_one("SELECT AVG(duration) a, SUM(duration) s FROM calls WHERE duration > 0")
    return {
        "calls": n("SELECT COUNT(*) FROM calls"),
        "customers": n("SELECT COUNT(*) FROM customers"),
        "completed": n("SELECT COUNT(*) FROM calls WHERE status = 'completed'"),
        "in_progress": n("SELECT COUNT(*) FROM calls WHERE status = 'in_progress'"),
        "qualified": n("SELECT COUNT(*) FROM calls WHERE outcome = 'qualified'"),
        "disqualified": n("SELECT COUNT(*) FROM calls WHERE outcome = 'disqualified'"),
        "transfer": n("SELECT COUNT(*) FROM calls WHERE outcome = 'transfer'"),
        "closed": n("SELECT COUNT(*) FROM calls WHERE outcome = 'closed'"),
        "recordings": n("SELECT COUNT(*) FROM calls WHERE recording_url IS NOT NULL AND recording_url != ''"),
        "transcripts": n("SELECT COUNT(*) FROM calls WHERE transcript IS NOT NULL AND transcript != ''"),
        "avg_duration": round((durations or {}).get("a") or 0, 1),
        "total_talk_seconds": int((durations or {}).get("s") or 0),
        "by_outcome": {r["outcome"]: r["c"] for r in by_outcome},
        "by_language": {r["language"]: r["c"] for r in by_language},
        "by_channel": {r["channel"]: r["c"] for r in by_channel},
    }


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _hydrate(row: dict) -> dict:
    for k in _JSON_FIELDS:
        v = row.get(k)
        if isinstance(v, str) and v:
            try:
                row[k] = json.loads(v)
            except (json.JSONDecodeError, TypeError):
                pass
    return row


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _seconds_since(started: str) -> int:
    from datetime import datetime, timezone
    try:
        start = datetime.strptime(started, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return 0
    return max(0, int((datetime.now(timezone.utc) - start).total_seconds()))
