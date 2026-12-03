"""Session wrapper + tool layer.

`Session` holds the slots for one call and drives the deterministic engine. It is
used by the local demo/tests directly, and exposes `dispatch()` which the phone
platform (Bolna) calls as function-calls. The LLM only phrases; these tools decide.

The same object is the single source of truth for the browser Studio, the CLI
simulator and the phone agent — so what you test offline is what ships.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import parsing, knowledge
from .eligibility import (
    LOAN_CAP, TENURE_MAX, TENURE_MIN, Decision, evaluate, next_question,
)
from .slots import SLOT_ORDER, Slots

_YES = re.compile(r"\b(yes|yeah|yep|yup|haan|ha|ji|ji haan|ok|okay|sure|fine|works|"
                 r"perfect|agreed|accept|theek|thik|bilkul|chalega|kar lo|kar lijiye|"
                 r"go ahead|proceed|done)\b", re.I)
_NO = re.compile(r"\b(no|nope|nahi|nah|not really|don'?t|dont|can'?t|cant|"
                r"not possible|nahi chahiye|nahi karunga|not interested)\b", re.I)
_HARD_NO = re.compile(r"not interested|don'?t call|do not call|stop calling|mat call|"
                      r"pareshan|nahi chahiye|not needed|no need|don'?t want (any |a )?loan",
                      re.I)
_BUSY = re.compile(r"\bbusy\b|call (me )?(later|tomorrow)|baad me|abhi nahi|"
                   r"not a good time|driving|in a meeting", re.I)

_TERMINAL = {"qualified", "disqualified", "transfer", "closed"}
_PENDING = {"negotiation", "needs_confirmation", "needs_clarification"}


@dataclass
class Session:
    customer_name: str = "Customer"
    language: str = "English"
    slots: Slots = field(default_factory=Slots)
    pending: Decision | None = None
    last: Decision | None = None
    outcome: str | None = None
    callback_time: str | None = None
    log: list[dict] = field(default_factory=list)

    # -- state changes ------------------------------------------------------
    def record(self, fields: dict, flags: dict | None = None,
               confirmed: dict | None = None) -> Decision:
        confirmed = confirmed or {}
        for name, value in (fields or {}).items():
            if name in SLOT_ORDER:
                self.slots.set(name, value, confirmed=confirmed.get(name, True))
        if flags:
            self.slots.add_flags(flags)
        return self.refresh()

    def refresh(self) -> Decision:
        decision = evaluate(self.slots)
        self.last = decision
        self.pending = decision if decision.status in _PENDING else None
        if decision.status in _TERMINAL:
            self.outcome = decision.status
        return decision

    def confirm(self, name: str) -> Decision:
        self.slots.confirm(name)
        return self.refresh()

    def reject_confirmation(self, name: str) -> Decision:
        """Customer said the (disqualifying) reading was wrong — drop it and re-ask."""
        self.slots.values.pop(name, None)
        self.slots.confirmed.discard(name)
        return self.refresh()

    def accept_offer(self) -> Decision:
        action = self.pending.action if self.pending else None
        if action == "offer_cap":
            self.slots.accept_cap(LOAN_CAP)
        elif action == "offer_tenure_min":
            self.slots.accept_tenure(TENURE_MIN)
        elif action == "offer_tenure_max":
            self.slots.accept_tenure(TENURE_MAX)
        return self.refresh()

    def decline_offer(self) -> Decision:
        action = self.pending.action if self.pending else None
        if action == "offer_cap":
            self.slots.set_flag("declined_cap")
        elif action in ("offer_tenure_min", "offer_tenure_max"):
            self.slots.set_flag("declined_tenure")
        return self.refresh()

    def set_transfer(self, reason: str = "existing loan / EMI reduction") -> Decision:
        self.slots.set_flag("existing_loan", True)
        return self.refresh()

    def schedule_callback(self, when: str) -> Decision:
        self.callback_time = when
        self.slots.set_flag("callback_requested", True)
        return self.refresh()

    # -- rule-based turn driver (CLI / tests, no LLM) ----------------------
    def respond(self, text: str) -> Decision:
        text = (text or "").strip()

        # Call-ending intents first, so we never push a customer who is done.
        if _HARD_NO.search(text):
            self.slots.set_flag("not_interested", True)
            return self.refresh()
        if _BUSY.search(text) and not self.pending:
            self.slots.set_flag("callback_requested", True)
            return self.refresh()

        if parsing.detect_transfer(text):
            self.slots.set_flag("existing_loan", True)
            return self.refresh()

        if self.pending and self.pending.status in _PENDING:
            if self.pending.action == "confirm" and self.pending.confirm_field:
                if _NO.search(text):
                    # Drop the shaky value, then keep reading the same sentence so
                    # "...no, it comes to my bank" can supply the correct answer.
                    self.reject_confirmation(self.pending.confirm_field)
                elif _YES.search(text):
                    return self.confirm(self.pending.confirm_field)
            elif _NO.search(text):
                return self.decline_offer()
            elif _YES.search(text):
                return self.accept_offer()

        # Categorical answers are unambiguous — record them directly.
        enums = parsing.extract_enums(text)
        if enums["flags"]:
            self.slots.add_flags(enums["flags"])

        # Numbers are ambiguous in free speech ("ten years" vs "ten lakh"). Use cue
        # words plus what the agent asked, and let parse_amount prefer unit-bearing
        # numbers so "60 lakh for 10 years" keeps tenure=10, amount=60L.
        missing = set(self.slots.missing())

        if parsing.has_year_cue(text):
            if "tenure" in missing:
                years = parsing.parse_tenure(text)
                if years is not None:
                    self.slots.set("tenure", years, confirmed=True)
            if "loan_amount" in missing and parsing.has_amount_cue(text):
                amount = parsing.parse_amount(text)
                if amount is not None:
                    self.slots.set("loan_amount", amount, confirmed=True)
        elif "market_value" in missing and parsing.normalize_market_value(text) == "unknown":
            self.slots.set("market_value", "unknown", confirmed=True)
        else:
            amount = parsing.parse_amount(text)
            if amount is not None:
                if "loan_amount" in missing:
                    self.slots.set("loan_amount", amount, confirmed=True)
                elif "market_value" in missing:
                    self.slots.set("market_value", amount, confirmed=True)

        for name, value in enums["fields"].items():
            if name in SLOT_ORDER:
                self.slots.set(name, value, confirmed=True)

        return self.refresh()

    # -- read helpers -------------------------------------------------------
    def spoken_next(self) -> str:
        d = self.last or self.refresh()
        if d.message:
            return d.message
        return next_question(self.slots) or "Could you tell me a little more?"

    def get_state(self) -> dict:
        d = self.last or self.refresh()
        return {
            "customer_name": self.customer_name,
            "language": self.language,
            "slots": self.slots.snapshot(),
            "decision": d.to_dict(),
            "outcome": self.outcome,
            "callback_time": self.callback_time,
        }


# ---------------------------------------------------------------------------
# Tool dispatch — wire these as function-calls on the voice platform.
# ---------------------------------------------------------------------------
_TOOL_NAMES = [
    "record_slot",
    "record_slots",
    "get_eligibility_state",
    "confirm_slot",
    "accept_offer",
    "decline_offer",
    "set_transfer",
    "schedule_callback",
    "get_lap_knowledge",
]


def _coerce_value(slot: str, value):
    """Voice platforms send everything as strings; coerce to slot types."""
    if slot == "market_value":
        s = str(value).strip()
        if s.lower() in ("", "none", "unknown", "n/a", "na"):
            return "unknown"
        return parsing.normalize_market_value(s)
    if slot in ("loan_amount", "tenure"):
        if isinstance(value, str) and value.strip().lower() in ("unknown", "none", ""):
            return None
        s = str(value).replace(",", "").strip()
        try:
            return int(float(s))
        except (TypeError, ValueError):
            # accept "60 lakh", "1 crore", "ten years" from the model
            return parsing.parse_tenure(s) if slot == "tenure" else parsing.parse_amount(s)
    return value


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or str(value).strip() == "":
        return True  # absent/blank confirmed field => treat as confirmed
    return str(value).strip().lower() in ("1", "true", "yes", "y", "haan", "confirmed")


def dispatch(name: str, args: dict | None, session: Session) -> dict:
    args = args or {}
    try:
        if name == "record_slot":
            slot = str(args.get("slot", "")).strip()
            value = _coerce_value(slot, args.get("value"))
            if slot not in SLOT_ORDER or value is None:
                return {"ok": False, "error": f"bad slot/value: {slot!r}={args.get('value')!r}"}
            d = session.record({slot: value}, None, {slot: _truthy(args.get("confirmed", True))})
            return {"ok": True, "decision": d.to_dict(), "state": session.slots.snapshot(),
                    "next_question": session.spoken_next()}
        if name == "record_slots":
            fields = args.get("fields") or {}
            flags = args.get("flags") or {}
            confirmed = args.get("confirmed") or {}
            d = session.record(fields, flags, confirmed)
            return {"ok": True, "decision": d.to_dict(), "state": session.slots.snapshot(),
                    "next_question": session.spoken_next()}
        if name == "get_eligibility_state":
            return {"ok": True, **session.get_state()}
        if name == "confirm_slot":
            d = session.confirm(args.get("slot", ""))
            return {"ok": True, "decision": d.to_dict(), "next_question": session.spoken_next()}
        if name == "accept_offer":
            return {"ok": True, "decision": session.accept_offer().to_dict()}
        if name == "decline_offer":
            return {"ok": True, "decision": session.decline_offer().to_dict()}
        if name == "set_transfer":
            return {"ok": True, "decision": session.set_transfer(args.get("reason", "")).to_dict()}
        if name == "schedule_callback":
            return {"ok": True, "decision": session.schedule_callback(args.get("when", "")).to_dict()}
        if name == "get_lap_knowledge":
            hit = knowledge.retrieve(args.get("query", ""))
            return {"ok": True, "found": bool(hit), **(hit or {})}
        return {"ok": False, "error": f"unknown tool {name!r}"}
    except Exception as exc:  # never crash the call on a tool error
        return {"ok": False, "error": str(exc)}


TOOL_SCHEMAS = [
    {
        "name": "record_slot",
        "description": "Record ONE eligibility data point the customer just gave. Preferred on "
                       "voice platforms (flat args). Use confirmed=false for a disqualifying value "
                       "from a garbled transcript so the engine asks to confirm before rejecting.",
        "input_schema": {
            "type": "object",
            "properties": {
                "slot": {"type": "string", "enum": [
                    "property_type", "ownership", "documents", "loan_amount",
                    "occupation", "income_mode", "market_value", "tenure"]},
                "value": {"type": "string", "description":
                          "property_type: residential|commercial|industrial|agricultural; "
                          "ownership: sole|joint|non_owner; "
                          "documents: originals_ready|not_available|pledged_with_bank; "
                          "loan_amount: rupees (e.g. 6000000); occupation: salaried|self_employed|other; "
                          "income_mode: bank|cash|mixed; market_value: rupees or 'unknown'; tenure: years"},
                "confirmed": {"type": "boolean", "description": "default true"},
            },
            "required": ["slot", "value"],
        },
    },
    {
        "name": "record_slots",
        "description": "Record any eligibility data points the customer just gave. "
                       "Use confirmed=false for a disqualifying value you are not sure about "
                       "(garbled transcript) so the engine asks to confirm first.",
        "input_schema": {
            "type": "object",
            "properties": {
                "fields": {"type": "object", "description": "slot -> value. Slots: "
                           "property_type(residential|commercial|industrial|agricultural), "
                           "ownership(sole|joint|non_owner), "
                           "documents(originals_ready|not_available|pledged_with_bank), "
                           "loan_amount(int rupees), occupation(salaried|self_employed|other), "
                           "income_mode(bank|cash|mixed), market_value(int|unknown), tenure(int years)"},
                "flags": {"type": "object", "description": "existing_loan/reduce_emi/balance_transfer/topup"},
                "confirmed": {"type": "object", "description": "slot -> bool (default true)"},
            },
            "required": ["fields"],
        },
    },
    {"name": "get_eligibility_state", "description": "Get current slots and the eligibility decision.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "confirm_slot", "description": "Mark a previously uncertain slot as confirmed.",
     "input_schema": {"type": "object", "properties": {"slot": {"type": "string"}},
                      "required": ["slot"]}},
    {"name": "accept_offer", "description": "Customer accepted the amount cap / tenure boundary.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "decline_offer", "description": "Customer declined the amount cap / tenure boundary.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "set_transfer", "description": "Route to the loan-transfer specialist (existing loan / EMI).",
     "input_schema": {"type": "object", "properties": {"reason": {"type": "string"}}}},
    {"name": "schedule_callback", "description": "Customer is busy; capture a callback time.",
     "input_schema": {"type": "object", "properties": {"when": {"type": "string"}},
                      "required": ["when"]}},
    {"name": "get_lap_knowledge", "description": "Look up a grounded LAP product answer.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}},
                      "required": ["query"]}},
]
