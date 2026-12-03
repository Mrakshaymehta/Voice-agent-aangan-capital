"""FastAPI backend: dashboard, call log, Studio, Bolna webhooks, free web calls.

One deterministic engine (app.tools.Session) backs every channel:
  - browser Studio (text + Sarvam voice)
  - Bolna Web Call (free browser WebRTC, no telephony)
  - Bolna phone calls / phone webhooks

Every call, customer, turn, slot snapshot and decision is written to SQLite so
the dashboard can show the complete picture after the call.

Run locally:
    uvicorn app.main:app --reload --port 8000
    open http://localhost:8000/dashboard
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import bolna, config, db, parsing, phrasing, sarvam, seed
from .scenarios import SCRIPTS
from .tools import Session, dispatch

app = FastAPI(title="Aangan Capital LAP Voice Agent", version="1.1")

_LOCK = threading.Lock()
_SESSIONS: dict[str, Session] = {}
_TRANSCRIPTS: dict[str, list[dict]] = {}
_CALL_DB: dict[str, int] = {}

_HERE = Path(__file__).resolve().parent
_STUDIO = _HERE / "studio.html"
_DASHBOARD = _HERE / "dashboard.html"


# ---------------------------------------------------------------------------
# startup
# ---------------------------------------------------------------------------
@app.on_event("startup")
def _startup() -> None:
    db.init_db()
    if config.SEED_DEMO:
        seed.seed_if_empty()


# ---------------------------------------------------------------------------
# session helpers
# ---------------------------------------------------------------------------
def _call_id(body: dict, request: Request) -> str:
    ud = body.get("user_data") or body.get("userdata") or {}
    if isinstance(ud, str):
        try:
            ud = json.loads(ud)
        except json.JSONDecodeError:
            ud = {}
    cid = (body.get("call_id") or (ud.get("call_id") if isinstance(ud, dict) else None)
           or request.headers.get("x-call-id") or request.query_params.get("call_id"))
    return str(cid) if cid else "default"


def _new_call_record(name: str, language: str, channel: str = "studio",
                     phone: str | None = None, city: str | None = None) -> int:
    cust_id = db.find_or_create_customer(name, phone, language, city, channel)
    return db.create_call(cust_id, name, phone, language, channel)


def _runtime_user_data(call_id: int, name: str, language: str) -> dict:
    from datetime import datetime
    now = datetime.now()
    return {
        "call_id": call_id,
        "customer_name": name,
        "language": language,
        "language_to_speak": language,
        "current_day": now.strftime("%A"),
        "current_date": now.strftime("%d %B %Y"),
        "current_time": now.strftime("%I:%M %p"),
    }


def _provider_id(data: dict | None) -> str | None:
    data = data or {}
    return (data.get("id") or data.get("call_id") or data.get("execution_id")
            or data.get("run_id"))


def _call_error_hint(err: str | None) -> str | None:
    if not err:
        return None
    low = str(err).lower()
    if "verified" in low:
        return ("Bolna trial accounts can only dial numbers verified on your account. "
                "Add your number in the Bolna dashboard under Phone Numbers / Verified "
                "numbers (OTP verification), then retry. Or use the free Browser call.")
    if "credit" in low or "balance" in low or "insufficient" in low:
        return "Top up your Bolna wallet, or use the free Browser call instead."
    return None


def _session(call_id: str, name: str = "Customer", language: str = "English",
             channel: str = "studio", phone: str | None = None,
             city: str | None = None) -> Session:
    with _LOCK:
        s = _SESSIONS.get(call_id)
        if s is not None:
            return s
        db_id = _CALL_DB.get(call_id)
        if db_id is None:
            try:
                db_id = int(call_id)
                if not db.get_call(db_id):
                    db_id = None
            except (TypeError, ValueError):
                db_id = None
        if db_id is None:
            db_id = _new_call_record(name, language, channel, phone, city)
        _CALL_DB[call_id] = db_id
        s = Session(customer_name=name, language=language)
        _SESSIONS[call_id] = s
        _TRANSCRIPTS[call_id] = []
        return s


def _db_id(call_id: str) -> int | None:
    return _CALL_DB.get(call_id)


def _ensure_session(call_id: str) -> Session:
    """Rebuild an in-memory Session from SQLite (e.g. after a restart)."""
    if call_id in _SESSIONS:
        return _SESSIONS[call_id]
    try:
        db_id = int(call_id)
    except (TypeError, ValueError):
        return _session(call_id)
    row = db.get_call(db_id)
    if not row:
        return _session(call_id)
    s = Session(customer_name=row.get("customer_name") or "Customer",
                language=row.get("language") or "English")
    slots = row.get("slots") or {}
    if isinstance(slots, dict):
        for k, v in (slots.get("values") or {}).items():
            try:
                s.slots.set(k, v, confirmed=k in set(slots.get("confirmed") or []))
            except KeyError:
                pass
        s.slots.add_flags(slots.get("flags") or {})
    _SESSIONS[call_id] = s
    _CALL_DB[call_id] = db_id
    _TRANSCRIPTS[call_id] = [{"role": t["role"], "text": t["text"]}
                             for t in db.list_turns(db_id)]
    if row.get("decision"):
        s.last = _decision_from_dict(row["decision"])
    s.outcome = row.get("outcome")
    return s


def _decision_from_dict(d: dict):
    from .eligibility import Decision
    return Decision(
        status=d.get("status", "in_progress"),
        action=d.get("action"),
        reason_code=d.get("reason_code"),
        message=d.get("message"),
        next_slot=d.get("next_slot"),
        confirm_field=d.get("confirm_field"),
        offer_value=d.get("offer_value"),
        missing=d.get("missing") or [],
    )


def _log_turn(call_id: str, role: str, text: str) -> None:
    with _LOCK:
        _TRANSCRIPTS.setdefault(call_id, []).append({"role": role, "text": text})
        db_id = _CALL_DB.get(call_id)
        if db_id:
            db.add_turn(db_id, role, text)
            db.update_call(db_id, transcript=db.transcript_text(db_id))


def _persist(call_id: str, s: Session) -> None:
    db_id = _CALL_DB.get(call_id)
    if not db_id:
        return
    d = s.last
    db.update_call(db_id, slots=s.slots.snapshot(),
                   decision=d.to_dict() if d else None)


def _maybe_log_outcome(call_id: str, s: Session) -> None:
    db_id = _CALL_DB.get(call_id)
    if not db_id or not s.outcome:
        return
    row = db.get_call(db_id) or {}
    if row.get("outcome") == s.outcome and row.get("status") == "completed":
        return
    d = s.last
    db.finalize_call(db_id, outcome=s.outcome,
                     reason_code=d.reason_code if d else None,
                     decision=d.to_dict() if d else None,
                     slots=s.slots.snapshot())


def _state(call_id: str, s: Session) -> dict:
    d = s.last or s.refresh()
    db_id = _CALL_DB.get(call_id)
    return {
        "call_id": call_id,
        "db_id": db_id,
        "customer_name": s.customer_name,
        "language": s.language,
        "slots": s.slots.snapshot(),
        "decision": d.to_dict(),
        "outcome": s.outcome,
        "terminal": s.outcome is not None,
        "transcript": _TRANSCRIPTS.get(call_id, []),
    }


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def studio() -> HTMLResponse:
    return HTMLResponse(_STUDIO.read_text(encoding="utf-8"))


@app.get("/studio", response_class=HTMLResponse)
def studio_page() -> HTMLResponse:
    return HTMLResponse(_STUDIO.read_text(encoding="utf-8"))


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(_DASHBOARD.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# health + services
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    st = db.stats()
    return {"ok": True, "sessions": len(_SESSIONS), "calls": st["calls"],
            "db": config.DB_PATH}


@app.get("/api/services")
def services() -> dict:
    me = bolna.user_me()
    data = me.get("data") if isinstance(me.get("data"), dict) else {}
    return {
        "sarvam": config.has_sarvam(),
        "bolna": config.has_bolna(),
        "agent": config.has_agent(),
        "telephony": config.has_telephony(),
        "web_call": config.has_bolna(),
        "public_base_url": config.PUBLIC_BASE_URL,
        "wallet": data.get("wallet") or data.get("wallet_balance") or data.get("balance"),
    }


class TTSReq(BaseModel):
    text: str
    language: str = "English"
    speaker: str = sarvam.DEFAULT_SPEAKER


@app.post("/api/tts")
def api_tts(req: TTSReq) -> JSONResponse:
    return JSONResponse(sarvam.tts(req.text, req.language, req.speaker))


class STTReq(BaseModel):
    audio_base64: str
    language: str = "English"


@app.post("/api/stt")
def api_stt(req: STTReq) -> JSONResponse:
    return JSONResponse(sarvam.stt(req.audio_base64, req.language))


# ---------------------------------------------------------------------------
# Studio call API (text + Sarvam voice)
# ---------------------------------------------------------------------------
@app.post("/api/call/start")
async def call_start(req: Request) -> JSONResponse:
    body = await req.json()
    name = str(body.get("name") or "Customer")
    language = str(body.get("language") or "English")
    phone = body.get("phone") or None
    city = body.get("city") or None
    db_id = _new_call_record(name, language, "studio", phone, city)
    call_id = str(db_id)
    s = _session(call_id, name, language, "studio", phone, city)
    opening = phrasing.opening(name, language)
    _log_turn(call_id, "agent", opening)
    _persist(call_id, s)
    return JSONResponse({"reply": opening, **_state(call_id, s)})


@app.post("/api/call/say")
async def call_say(req: Request) -> JSONResponse:
    body = await req.json()
    call_id = str(body.get("call_id") or "default")
    text = str(body.get("text") or "")
    s = _ensure_session(call_id)
    if s.outcome:
        return JSONResponse({"reply": "This call has already ended.", **_state(call_id, s)})
    _log_turn(call_id, "customer", text)
    s.respond(text)
    reply = phrasing.speak(s, s.language)
    _log_turn(call_id, "agent", reply)
    _persist(call_id, s)
    _maybe_log_outcome(call_id, s)
    return JSONResponse({"reply": reply, **_state(call_id, s)})


@app.get("/api/call/state/{call_id}")
def call_state(call_id: str) -> JSONResponse:
    s = _ensure_session(call_id)
    return JSONResponse(_state(call_id, s))


@app.post("/api/call/scenario/{key}")
async def call_scenario(key: str) -> JSONResponse:
    script = SCRIPTS.get(key)
    if script is None:
        return JSONResponse({"error": f"unknown scenario {key!r}"}, status_code=404)
    name, language, channel = "Rahul", "English", "scenario"
    db_id = _new_call_record(name, language, channel)
    call_id = str(db_id)
    s = _session(call_id, name, language, channel)
    _log_turn(call_id, "agent", phrasing.opening(name, language))
    for text in script:
        _log_turn(call_id, "customer", text)
        s.respond(text)
        _log_turn(call_id, "agent", phrasing.speak(s, s.language))
        if s.outcome:
            break
    _persist(call_id, s)
    _maybe_log_outcome(call_id, s)
    return JSONResponse(_state(call_id, s))


# ---------------------------------------------------------------------------
# Dashboard read API
# ---------------------------------------------------------------------------
@app.get("/api/stats")
def stats() -> dict:
    return db.stats()


@app.get("/api/calls")
def calls(status: str | None = None, outcome: str | None = None,
          language: str | None = None, channel: str | None = None,
          q: str | None = None, limit: int = 200) -> dict:
    rows = db.list_calls(status=status, outcome=outcome, language=language,
                         channel=channel, q=q, limit=limit)
    return {"count": len(rows), "calls": rows}


@app.get("/api/calls/{call_id}")
def call_detail(call_id: int) -> JSONResponse:
    row = db.call_detail(call_id)
    if not row:
        return JSONResponse({"error": "not found"}, status_code=404)
    row["live"] = str(call_id) in _SESSIONS
    return JSONResponse(row)


@app.post("/api/calls/{call_id}/end")
async def call_end(call_id: int) -> JSONResponse:
    row = db.get_call(call_id)
    if not row:
        return JSONResponse({"error": "not found"}, status_code=404)
    s = _SESSIONS.get(str(call_id))
    if s and s.outcome:
        _maybe_log_outcome(str(call_id), s)
    else:
        db.finalize_call(call_id, status="completed")
    return JSONResponse({"ok": True, "call": db.get_call(call_id)})


@app.get("/api/customers")
def customers() -> dict:
    return {"customers": db.list_customers()}


@app.get("/api/outcomes")
def outcomes() -> dict:
    rows = db.query(
        "SELECT id AS call_id, customer_name AS customer, language, outcome, reason_code, "
        "slots, started_at FROM calls WHERE outcome IS NOT NULL ORDER BY id DESC")
    for r in rows:
        if isinstance(r.get("slots"), str):
            try:
                r["slots"] = json.loads(r["slots"])
            except json.JSONDecodeError:
                pass
    return {"count": len(rows), "outcomes": rows}


# ---------------------------------------------------------------------------
# Free browser Web Call (Bolna WebRTC) — no telephony needed
# ---------------------------------------------------------------------------
class WebSessionReq(BaseModel):
    language: str = "English"
    name: str = "Customer"
    phone: str | None = None
    city: str | None = None
    call_id: int | None = None


@app.post("/api/bolna/session")
def bolna_session(req: WebSessionReq) -> JSONResponse:
    agent_id = config.agent_for(req.language)
    if not agent_id:
        return JSONResponse({"ok": False, "error": "No Bolna agent configured."}, status_code=400)

    if req.call_id:
        db_id = req.call_id
        row = db.get_call(db_id)
        name = (row or {}).get("customer_name") or req.name
        language = (row or {}).get("language") or req.language
    else:
        name, language = req.name, req.language
        db_id = _new_call_record(name, language, "web", req.phone, req.city)
        db.update_call(db_id, status="in_progress")

    user_data = _runtime_user_data(db_id, name, language)
    res = bolna.mint_web_session(agent_id, user_data)
    if not res.get("ok"):
        return JSONResponse({"ok": False, "call_id": db_id,
                             "error": res.get("error"), "hint": res.get("hint")},
                            status_code=res.get("status", 502) if res.get("status", 502) >= 400 else 502)
    session = res["session"] or {}
    run_id = session.get("run_id")
    if db_id and run_id:
        db.update_call(db_id, provider_call_id=run_id, channel="web", status="in_progress")
    return JSONResponse({"ok": True, "call_id": db_id, "session": session, "run_id": run_id,
                         "agent_id": agent_id, "language": language})


@app.get("/api/bolna/me")
def bolna_me() -> JSONResponse:
    return JSONResponse(bolna.user_me())


# ---------------------------------------------------------------------------
# Phone call from the dashboard (Bolna wallet credits)
# ---------------------------------------------------------------------------
class PhoneCallReq(BaseModel):
    phone: str | None = None


@app.post("/api/calls/{call_id}/phone-call")
def phone_call(call_id: int, req: PhoneCallReq) -> JSONResponse:
    row = db.get_call(call_id)
    if not row:
        return JSONResponse({"ok": False, "error": "call not found"}, status_code=404)
    phone = (req.phone or row.get("phone") or "").strip()
    if not phone:
        return JSONResponse({"ok": False, "error": "No phone number for this call."},
                            status_code=400)
    agent_id = config.agent_for(row.get("language") or "English")
    user_data = _runtime_user_data(call_id, row.get("customer_name") or "Customer",
                                   row.get("language") or "English")
    res = bolna.place_call(agent_id, phone, user_data)
    if not res.get("ok"):
        return JSONResponse({"ok": False, "error": res.get("error"),
                             "hint": _call_error_hint(res.get("error"))}, status_code=502)
    data = res.get("data") or {}
    db.update_call(call_id, channel="phone", phone=phone,
                   provider_call_id=_provider_id(data), status="in_progress")
    return JSONResponse({"ok": True, "provider": data, "call": db.get_call(call_id)})


class PhoneStartReq(BaseModel):
    name: str = "Customer"
    phone: str
    language: str = "English"
    city: str | None = None


@app.post("/api/calls/phone-start")
def phone_start(req: PhoneStartReq) -> JSONResponse:
    """Create a call record and dial the number now (Bolna wallet credits)."""
    name = (req.name or "Customer").strip()
    phone = (req.phone or "").strip()
    language = req.language or "English"
    if not phone:
        return JSONResponse({"ok": False, "error": "Enter a phone number."}, status_code=400)
    agent_id = config.agent_for(language)
    if not agent_id:
        return JSONResponse({"ok": False, "error": "No Bolna agent configured."},
                            status_code=400)
    db_id = _new_call_record(name, language, "phone", phone, req.city)
    res = bolna.place_call(agent_id, phone, _runtime_user_data(db_id, name, language))
    if not res.get("ok"):
        db.update_call(db_id, status="abandoned")
        return JSONResponse({"ok": False, "call_id": db_id, "error": res.get("error"),
                             "hint": _call_error_hint(res.get("error"))}, status_code=502)
    data = res.get("data") or {}
    db.update_call(db_id, channel="phone", phone=phone,
                   provider_call_id=_provider_id(data), status="in_progress")
    return JSONResponse({"ok": True, "call_id": db_id, "provider": data,
                         "call": db.get_call(db_id)})


class ProviderReq(BaseModel):
    provider_call_id: str


@app.post("/api/calls/{call_id}/provider")
def set_provider(call_id: int, req: ProviderReq) -> JSONResponse:
    row = db.get_call(call_id)
    if not row:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    db.update_call(call_id, provider_call_id=req.provider_call_id)
    return JSONResponse({"ok": True})


@app.post("/api/calls/{call_id}/refresh")
def refresh_call(call_id: int) -> JSONResponse:
    row = db.get_call(call_id)
    if not row:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    provider_id = row.get("provider_call_id")
    if not provider_id:
        return JSONResponse({"ok": False, "error": "no provider call id yet"}, status_code=400)
    res = bolna.fetch_call(provider_id)
    if not res.get("ok"):
        return JSONResponse({"ok": False, "error": res.get("error")}, status_code=502)
    data = res.get("data") or {}
    fields: dict[str, Any] = {}
    td = data.get("telephony_data") or {}
    if data.get("transcript"):
        fields["transcript"] = _transcript_to_text(data["transcript"])
    recording = data.get("recording_url") or td.get("recording_url")
    if recording:
        fields["recording_url"] = recording
    duration = data.get("conversation_duration")
    if duration is None:
        duration = data.get("duration")
    if duration is None:
        duration = td.get("duration")
    if duration is not None:
        try:
            fields["duration"] = int(float(duration))
        except (TypeError, ValueError):
            pass
    if data.get("status"):
        fields["status"] = "completed" if str(data["status"]).lower() in (
            "completed", "ended", "finished", "done") else row.get("status")
    cost = data.get("total_cost")
    if cost is None:
        cost = data.get("cost")
    if cost is not None:
        try:
            fields["cost"] = float(cost)
        except (TypeError, ValueError):
            pass
    if fields.get("transcript"):
        _ingest_transcript(call_id, fields["transcript"])
    if fields:
        db.update_call(call_id, **fields)
    return JSONResponse({"ok": True, "call": db.get_call(call_id)})


def _transcript_to_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, dict):
                role = item.get("role") or item.get("speaker") or "Speaker"
                text = (item.get("content") or item.get("text") or item.get("message")
                        or item.get("transcript") or "")
                lines.append(f"{role}: {text}")
            else:
                lines.append(str(item))
        return "\n".join(lines)
    return json.dumps(value, ensure_ascii=False)


_ROLE_MAP = {"agent": "agent", "assistant": "agent", "bot": "agent",
             "customer": "customer", "user": "customer", "human": "customer",
             "system": "system"}


def _split_transcript(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in str(text or "").splitlines():
        m = re.match(r"^\s*([A-Za-z]+)\s*:\s*(.*)$", line)
        if m:
            role = _ROLE_MAP.get(m.group(1).lower(), "system")
            out.append((role, m.group(2).strip()))
        elif line.strip():
            out.append(("system", line.strip()))
    return out


def _ingest_transcript(call_id: int, text: str) -> None:
    """Replay a fetched transcript through the engine to rebuild slots/decision.

    The prompt-driven phone/web agent does not call our tools, so after a call we
    reconstruct the 7-point state from the customer turns. Never overwrites a
    call that already has slots (e.g. one that used the tool webhook live).
    """
    row = db.get_call(call_id) or {}
    if row.get("slots"):
        return
    parts = _split_transcript(text)
    if not parts:
        return
    s = Session(customer_name=row.get("customer_name") or "Customer",
                language=row.get("language") or "English")
    for role, body in parts:
        if role == "customer" and body:
            s.respond(body)
            if s.outcome:
                break
    d = s.last
    fields: dict[str, Any] = {"slots": s.slots.snapshot()}
    if d:
        fields["decision"] = d.to_dict()
    if s.outcome:
        fields["outcome"] = s.outcome
        fields["reason_code"] = d.reason_code if d else None
    db.update_call(call_id, **fields)
    if not db.list_turns(call_id):
        for role, body in parts:
            if body:
                db.add_turn(call_id, role, body)


# ---------------------------------------------------------------------------
# Bolna: tool calls + per-utterance observer (phone path)
# ---------------------------------------------------------------------------
@app.post("/aangan/tool")
async def aangan_tool(req: Request) -> JSONResponse:
    body = await req.json()
    call_id = _call_id(body, req)
    s = _session(call_id, channel="phone")
    if call_id not in _CALL_DB or _CALL_DB.get(call_id) is None:
        _CALL_DB[call_id] = _new_call_record(s.customer_name, s.language, "phone")

    name = body.get("name") or body.get("tool_name") or body.get("function")
    args = body.get("input") or body.get("arguments") or body.get("args")
    if args is None:
        known = {"name", "tool_name", "function", "user_data", "userdata", "call_id"}
        args = {k: v for k, v in body.items() if k not in known}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}

    result = dispatch(str(name), args, s)
    _persist(call_id, s)
    _maybe_log_outcome(call_id, s)
    return JSONResponse(result)


@app.post("/aangan/observe")
async def aangan_observe(req: Request) -> JSONResponse:
    body = await req.json()
    call_id = _call_id(body, req)
    s = _session(call_id, channel="phone")
    if _CALL_DB.get(call_id) is None:
        _CALL_DB[call_id] = _new_call_record(s.customer_name, s.language, "phone")
    utterance = str(body.get("utterance") or body.get("text") or "")
    if utterance:
        _log_turn(call_id, "customer", utterance)

    instruction = None
    if parsing.detect_transfer(utterance):
        s.set_transfer()
        instruction = ("Customer has an existing loan/mortgage or wants EMI reduction. "
                       "Do NOT continue qualification — thank them and route to the "
                       "loan-transfer specialist now.")
    _persist(call_id, s)
    _maybe_log_outcome(call_id, s)
    return JSONResponse({"ok": True, "instruction": instruction,
                         "decision": s.last.to_dict() if s.last else None})


@app.post("/webhooks/call-status")
async def call_status(req: Request) -> dict:
    body = await req.json()
    provider_id = str(body.get("call_id") or body.get("execution_id")
                      or body.get("run_id") or "")
    row = db.get_call_by_provider(provider_id) if provider_id else None
    if not row:
        call_id = _call_id(body, req)
        db_id = _CALL_DB.get(call_id)
        row = db.get_call(db_id) if db_id else None
    if not row:
        return {"ok": True, "note": "no matching call"}

    fields: dict[str, Any] = {}
    if body.get("duration") is not None:
        try:
            fields["duration"] = int(float(body["duration"]))
        except (TypeError, ValueError):
            pass
    if body.get("cost") is not None:
        try:
            fields["cost"] = float(body["cost"])
        except (TypeError, ValueError):
            pass
    if body.get("recording_url"):
        fields["recording_url"] = body["recording_url"]
    if body.get("transcript"):
        fields["transcript"] = _transcript_to_text(body["transcript"])
    event = str(body.get("status") or body.get("event") or "").lower()
    if event in ("completed", "ended", "finished", "done", "call_ended", "hangup"):
        fields["status"] = "completed"
    if fields.get("transcript"):
        _ingest_transcript(row["id"], fields["transcript"])
    if fields:
        db.update_call(row["id"], **fields)

    s = _SESSIONS.get(str(row["id"]))
    if s:
        _maybe_log_outcome(str(row["id"]), s)
    return {"ok": True, "event": event, "call_id": row["id"]}
