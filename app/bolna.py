"""Bolna API client: free browser Web-Call sessions, outbound calls, call data.

The browser never sees the API key. The dashboard asks our backend to mint a
short-lived Web-Call session; we proxy that to Bolna. Phone calls use the normal
/call endpoint (spends Bolna wallet credits).
"""
from __future__ import annotations

import httpx

from . import config

BASE = "https://api.bolna.ai"


def _headers() -> dict:
    return {"Authorization": f"Bearer {config.BOLNA_API_KEY}",
            "Content-Type": "application/json"}


def available() -> bool:
    return bool(config.BOLNA_API_KEY)


def user_me() -> dict:
    if not available():
        return {"ok": False, "error": "BOLNA_API_KEY not set"}
    try:
        r = httpx.get(f"{BASE}/user/me", headers=_headers(), timeout=20)
        return {"ok": r.status_code < 400, "status": r.status_code, "data": _safe(r)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def mint_web_session(agent_id: str, user_data: dict | None = None) -> dict:
    """Create a short-lived, single-use Web-Call session (~120s TTL).

    Requires Bolna's Web Call SDK beta to be enabled on the account.
    """
    if not available():
        return {"ok": False, "status": 400, "error": "BOLNA_API_KEY not set"}
    if not agent_id:
        return {"ok": False, "status": 400, "error": "no agent id for this language"}
    payload = {"agent_id": agent_id, "user_data": user_data or {}}
    try:
        r = httpx.post(f"{BASE}/web-call/session", headers=_headers(),
                       json=payload, timeout=30)
        data = _safe(r)
        if r.status_code < 400:
            return {"ok": True, "status": r.status_code, "session": data}
        hint = None
        if r.status_code in (403, 404):
            hint = ("Web calls may not be enabled on this Bolna account yet. "
                    "Ask Bolna support to enable the Web Call SDK, or use the "
                    "Bolna dashboard web call / the local Sarvam Studio.")
        return {"ok": False, "status": r.status_code, "error": _error(data), "hint": hint}
    except Exception as exc:
        return {"ok": False, "status": 502, "error": str(exc)}


def place_call(agent_id: str, phone: str, user_data: dict | None = None) -> dict:
    if not available():
        return {"ok": False, "error": "BOLNA_API_KEY not set"}
    if not agent_id:
        return {"ok": False, "error": "no agent id for this language"}
    payload = {
        "agent_id": agent_id,
        "recipient_phone_number": phone,
        "user_data": user_data or {},
    }
    try:
        r = httpx.post(f"{BASE}/call", headers=_headers(), json=payload, timeout=40)
        data = _safe(r)
        return {"ok": r.status_code < 400, "status": r.status_code,
                "data": data, "error": None if r.status_code < 400 else _error(data)}
    except Exception as exc:
        return {"ok": False, "status": 502, "error": str(exc)}


def fetch_call(execution_id: str) -> dict:
    """Best-effort pull of call status / transcript / recording from Bolna."""
    if not available() or not execution_id:
        return {"ok": False, "error": "not configured"}
    for path in (f"/call/{execution_id}", f"/executions/{execution_id}"):
        try:
            r = httpx.get(f"{BASE}{path}", headers=_headers(), timeout=30)
            if r.status_code < 400:
                return {"ok": True, "status": r.status_code, "data": _safe(r)}
        except Exception:
            continue
    return {"ok": False, "error": "could not fetch call"}


def _safe(r: httpx.Response):
    try:
        return r.json()
    except Exception:
        return r.text


def _error(data) -> str:
    if isinstance(data, dict):
        return str(data.get("message") or data.get("error") or data.get("detail") or data)
    return str(data)[:300]
