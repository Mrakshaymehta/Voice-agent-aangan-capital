#!/usr/bin/env python3
"""Place a real outbound call via Bolna and register it in the call log.

    python scripts/make_call.py --to +919876543210 --language Hindi --name Rahul
    python scripts/make_call.py --to +919876543210 --language English --dry-run

Requires BOLNA_API_KEY and a created agent id. No from_phone_number is sent, so
Bolna uses its default number. Calls consume Bolna wallet credits. For a
zero-cost demo, use the browser Web Call or the Studio instead.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, db  # noqa: E402

BASE = "https://api.bolna.ai"


def _provider_id(data: dict) -> str | None:
    return (data.get("id") or data.get("call_id") or data.get("execution_id")
            or data.get("run_id"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", required=True, help="recipient phone in E.164, e.g. +919876543210")
    ap.add_argument("--language", default="Hindi", choices=["Hindi", "English", "hi", "en"])
    ap.add_argument("--name", default="Customer")
    ap.add_argument("--city", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    language = "Hindi" if args.language.lower().startswith("hi") else "English"

    agent_id = config.agent_for(language)
    if not config.has_bolna() or not agent_id:
        print("Need BOLNA_API_KEY and an agent id. Run:")
        print("  python scripts/create_bolna_agent.py --language", language)
        return 1

    now = datetime.now()
    runtime = {
        "customer_name": args.name,
        "language": language,
        "language_to_speak": language,
        "current_day": now.strftime("%A"),
        "current_date": now.strftime("%d %B %Y"),
        "current_time": now.strftime("%I:%M %p"),
    }

    if args.dry_run:
        print("agent:", agent_id, "| to:", args.to, "| language:", language)
        print("dry-run payload:", {"agent_id": agent_id,
                                   "recipient_phone_number": args.to,
                                   "user_data": runtime})
        return 0

    db.init_db()
    cust_id = db.find_or_create_customer(args.name, args.to, language, args.city, "phone")
    call_id = db.create_call(cust_id, args.name, args.to, language, "phone")
    payload = {
        "agent_id": agent_id,
        "recipient_phone_number": args.to,
        "user_data": {**runtime, "call_id": call_id},
    }

    print("agent:", agent_id, "| to:", args.to, "| language:", language,
          "| call_id:", call_id)
    try:
        r = httpx.post(
            f"{BASE}/call",
            headers={"Authorization": f"Bearer {config.BOLNA_API_KEY}",
                     "Content-Type": "application/json"},
            json=payload, timeout=30.0,
        )
    except Exception as exc:
        db.update_call(call_id, status="abandoned")
        print("request failed:", exc)
        return 1

    print("HTTP", r.status_code)
    print(r.text[:800])
    if r.status_code < 400:
        try:
            data = r.json()
        except Exception:
            data = {}
        db.update_call(call_id, provider_call_id=_provider_id(data), status="in_progress")
        print(f"Track it at http://localhost:8000/dashboard (call #{call_id})")
        return 0

    db.update_call(call_id, status="abandoned")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
