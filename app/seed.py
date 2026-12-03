"""Seed a few realistic demo calls so the dashboard is never empty.

Runs the same deterministic engine + phrasing the live agent uses, then writes
the full transcript, slot snapshots and outcomes to SQLite. Idempotent: does
nothing once any call exists.
"""
from __future__ import annotations

from . import db, phrasing
from .scenarios import SCRIPTS
from .tools import Session

# (name, phone, language, city, channel, scenario, stop_after)
_DEMO = [
    ("Rahul Sharma", "+919812340001", "English", "Pune", "web", "happy", None),
    ("Priya Nair", "+919812340002", "Hindi", "Mumbai", "web", "cash", None),
    ("Arjun Mehta", "+919812340003", "English", "Bengaluru", "phone", "transfer", None),
    ("Kavya Reddy", "+919812340004", "Hindi", "Hyderabad", "phone", "agri", None),
    ("Sanjay Gupta", "+919812340005", "English", "Delhi", "studio", "overcap", None),
    ("Neha Joshi", "+919812340006", "Hindi", "Ahmedabad", "web", "happy", 4),
]

_SUMMARY = {
    "qualified": "All seven points verified; qualified for the pre-approved LAP offer.",
    "disqualified": "Did not meet the eligibility rules for this offer.",
    "transfer": "Existing loan / EMI reduction — routed to the loan-transfer specialist.",
    "closed": "Customer declined or asked not to continue.",
}


def seed_if_empty() -> int:
    if db.query("SELECT 1 FROM calls LIMIT 1"):
        return 0
    created = 0
    for name, phone, language, city, channel, key, stop_after in _DEMO:
        script = SCRIPTS.get(key)
        if not script:
            continue
        cust_id = db.create_customer(name, phone, language, city, channel)
        call_id = db.create_call(cust_id, name, phone, language, channel)
        session = Session(customer_name=name, language=language)

        opening = phrasing.opening(name, language)
        db.add_turn(call_id, "agent", opening)
        for i, text in enumerate(script):
            if stop_after is not None and i >= stop_after:
                break
            db.add_turn(call_id, "customer", text)
            session.respond(text)
            reply = phrasing.speak(session, language)
            db.add_turn(call_id, "agent", reply)
            if session.outcome:
                break

        d = session.last
        transcript = db.transcript_text(call_id)
        duration = max(24, len(db.list_turns(call_id)) * 16)
        db.update_call(call_id, slots=session.slots.snapshot(),
                       decision=d.to_dict() if d else None,
                       transcript=transcript, duration=duration)
        if session.outcome:
            db.finalize_call(call_id, outcome=session.outcome,
                             reason_code=d.reason_code if d else None,
                             decision=d.to_dict() if d else None,
                             slots=session.slots.snapshot())
            db.update_call(call_id, transcript=transcript, duration=duration,
                           summary=_SUMMARY.get(session.outcome))
        created += 1
    return created
