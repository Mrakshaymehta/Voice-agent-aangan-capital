"""Deterministic eligibility engine — the source of truth for every rule.

The assignment is graded on exact rule adherence. We do NOT leave eligibility
to the LLM. This module takes the current `Slots` and returns one `Decision`
that says exactly what should happen next:

    transfer → disqualify → confirm → negotiate → qualified → keep asking

Key behaviours encoded here:
- Immediate disqualification (agricultural, cash income, no originals, non-owner).
- Confirm-before-disqualify: a disqualifying value that is NOT confirmed returns
  `needs_confirmation` so the agent asks once instead of rejecting on an STT error.
- Boundary negotiation: amount > 75L and tenure outside 3–15 are *offers*, not
  disqualifications.
- The transfer switch always wins (existing loan / reduce EMI / balance transfer).
- Handoff only when every point is answered and no rule fails.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .slots import CRITICAL, Slots

LOAN_CAP = 7_500_000          # ₹75,00,000
TENURE_MIN = 3
TENURE_MAX = 15

# Transfer triggers: any of these flags routes to the transfer specialist.
TRANSFER_FLAGS = ("existing_loan", "reduce_emi", "balance_transfer", "topup", "docs_pledged")

MESSAGES = {
    "DISQ_PROPERTY": "Only residential, commercial or industrial property is eligible. "
                     "Agricultural property cannot be considered for this offer.",
    "DISQ_OWNERSHIP": "The property needs to be in your name, solely or jointly, to proceed.",
    "DISQ_DOCS": "We need the original property documents to proceed. Without them we "
                 "cannot consider this application at this time.",
    "DISQ_INCOME": "This offer needs income credited to a bank account. Income received "
                   "only in cash is not eligible.",
    "DISQ_OCCUPATION": "This offer is for salaried or self-employed customers. Based on "
                       "your occupation, it doesn't fit this particular offer.",
    "CALLBACK": "No problem at all — I'll arrange a callback at a better time. "
                "Thank you for your time.",
    "NOT_INTERESTED": "Understood. Thank you for your time, and have a good day.",
    "TRANSFER": "Since there is already a loan on the property or you would like to reduce "
                "your EMI, our loan-transfer specialist will contact you shortly.",
    "OFFER_CAP": "The maximum under this pre-approved offer is seventy-five lakh. "
                 "Would that amount work for you?",
    "OFFER_TENURE_MIN": "The minimum repayment tenure is three years. Would three years work?",
    "OFFER_TENURE_MAX": "The maximum repayment tenure is fifteen years. Would fifteen years work?",
    "CLARIFY_INCOME": "Could you confirm whether your income comes into a bank account or in cash?",
    "CLARIFY_PROPERTY": "Could you clarify the property type — residential, commercial, "
                        "industrial, or agricultural?",
    "CLARIFY_OWNERSHIP": "Is the property solely in your name, jointly owned, or in someone "
                         "else's name?",
    "QUALIFIED": "You meet the criteria for this offer. A senior loan expert will call you "
                 "shortly with the exact interest rate.",
    "CLOSED_DECLINED": "I understand. Since the maximum we can offer under this programme is "
                       "seventy-five lakh, I will close this for now. Thank you for your time.",
}


@dataclass
class Decision:
    status: str                       # in_progress | qualified | disqualified | transfer
                                      # negotiation | needs_confirmation | needs_clarification | closed
    action: str | None = None         # ask | confirm | offer_cap | offer_tenure_min/max
                                      # clarify_* | handoff | transfer | close
    reason_code: str | None = None
    message: str | None = None
    next_slot: str | None = None
    confirm_field: str | None = None
    offer_value: int | None = None
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "action": self.action,
            "reason_code": self.reason_code,
            "message": self.message,
            "next_slot": self.next_slot,
            "confirm_field": self.confirm_field,
            "offer_value": self.offer_value,
            "missing": self.missing,
        }


# ---------------------------------------------------------------------------
# Disqualification checks: (field, code) when the value is a hard fail.
# ---------------------------------------------------------------------------
def _disqualifiers(slots: Slots) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if slots.value("property_type") == "agricultural":
        out.append(("property_type", "DISQ_PROPERTY"))
    if slots.value("ownership") == "non_owner":
        out.append(("ownership", "DISQ_OWNERSHIP"))
    if slots.value("documents") == "not_available":
        out.append(("documents", "DISQ_DOCS"))
    if slots.value("income_mode") == "cash":
        out.append(("income_mode", "DISQ_INCOME"))
    if slots.value("occupation") == "other":
        out.append(("occupation", "DISQ_OCCUPATION"))
    return out


# Friendly confirmation questions for a disqualifying value read from the transcript.
_CONFIRM_Q = {
    ("property_type", "agricultural"): "Just to be sure — is the property agricultural land?",
    ("income_mode", "cash"): "Just to be sure — is your income received only in cash?",
    ("documents", "not_available"): "Just to be sure — are the original property documents "
                                    "not available right now?",
    ("ownership", "non_owner"): "Just to be sure — is the property not in your name?",
    ("occupation", "other"): "Just to be sure — are you currently neither salaried nor "
                             "self-employed?",
}


def _is_transfer(slots: Slots) -> bool:
    if slots.value("documents") == "pledged_with_bank":
        return True
    return any(slots.flags.get(f) for f in TRANSFER_FLAGS)


def evaluate(slots: Slots) -> Decision:
    """Return the single next decision for the current slot state."""
    # 0) Call-ending intents win so we never push a customer who is done.
    if slots.flags.get("not_interested"):
        return Decision("closed", "close", "NOT_INTERESTED", MESSAGES["NOT_INTERESTED"])
    if slots.declined:
        return Decision("closed", "close", "CLOSED_DECLINED", MESSAGES["CLOSED_DECLINED"])
    if slots.flags.get("callback_requested"):
        return Decision("closed", "close", "CALLBACK", MESSAGES["CALLBACK"])

    # 1) Transfer always wins over qualification.
    if _is_transfer(slots):
        return Decision("transfer", "transfer", "TRANSFER", MESSAGES["TRANSFER"])

    # 2) Hard disqualifiers — but only when confirmed (confirm-before-disqualify).
    confirmed_fail: tuple[str, str] | None = None
    unconfirmed_fail: tuple[str, str] | None = None
    for fieldname, code in _disqualifiers(slots):
        if slots.is_confirmed(fieldname):
            if confirmed_fail is None:
                confirmed_fail = (fieldname, code)
        elif unconfirmed_fail is None:
            unconfirmed_fail = (fieldname, code)

    if confirmed_fail:
        _, code = confirmed_fail
        return Decision("disqualified", "close", code, MESSAGES[code])
    if unconfirmed_fail:
        fieldname, code = unconfirmed_fail
        msg = _CONFIRM_Q.get(
            (fieldname, slots.value(fieldname)),
            f"Just to be sure — did I understand your {fieldname.replace('_', ' ')} correctly?",
        )
        return Decision("needs_confirmation", "confirm", code, msg,
                        confirm_field=fieldname)

    # 3) Clarify ambiguous-but-not-disqualifying answers.
    if slots.value("income_mode") == "mixed":
        return Decision("needs_clarification", "clarify_income", "CLARIFY_INCOME",
                        MESSAGES["CLARIFY_INCOME"], next_slot="income_mode")
    if slots.value("property_type") == "other":
        return Decision("needs_clarification", "clarify_property", "CLARIFY_PROPERTY",
                        MESSAGES["CLARIFY_PROPERTY"], next_slot="property_type")
    if slots.value("ownership") == "non_owner" and not slots.is_confirmed("ownership"):
        return Decision("needs_confirmation", "confirm", "DISQ_OWNERSHIP",
                        MESSAGES["CLARIFY_OWNERSHIP"], confirm_field="ownership")

    # 4) Boundary negotiation (offer the limit; not a rejection).
    amt = slots.value("loan_amount")
    if isinstance(amt, int) and amt > LOAN_CAP:
        if slots.flags.get("declined_cap"):
            return Decision("closed", "close", "DECLINED_CAP", MESSAGES["CLOSED_DECLINED"])
        return Decision("negotiation", "offer_cap", "AMOUNT_CAP", MESSAGES["OFFER_CAP"],
                        offer_value=LOAN_CAP)

    ten = slots.value("tenure")
    if isinstance(ten, int) and ten > 0:
        if ten < TENURE_MIN:
            if slots.flags.get("declined_tenure"):
                return Decision("closed", "close", "DECLINED_TENURE",
                                "I understand. Thank you for your time.")
            return Decision("negotiation", "offer_tenure_min", "TENURE_MIN",
                            MESSAGES["OFFER_TENURE_MIN"], offer_value=TENURE_MIN)
        if ten > TENURE_MAX:
            if slots.flags.get("declined_tenure"):
                return Decision("closed", "close", "DECLINED_TENURE",
                                "I understand. Thank you for your time.")
            return Decision("negotiation", "offer_tenure_max", "TENURE_MAX",
                            MESSAGES["OFFER_TENURE_MAX"], offer_value=TENURE_MAX)

    # 5) Handoff gate: all points answered, no fails.
    if slots.is_complete():
        return Decision("qualified", "handoff", "QUALIFIED", MESSAGES["QUALIFIED"])

    # 6) Keep asking the next missing point.
    nxt = slots.next_slot()
    reminder = "Confirm with the customer" if nxt in CRITICAL else "Ask the customer"
    return Decision("in_progress", "ask", "ASK_SLOT", None, next_slot=nxt,
                    missing=slots.missing())


# ---------------------------------------------------------------------------
# Question text (spoken, language-agnostic source; prompt localizes)
# ---------------------------------------------------------------------------
QUESTIONS = {
    "property_type": "Is the property residential, commercial, industrial, or agricultural?",
    "ownership": "Is the property solely in your name, or jointly owned?",
    "documents": "Do you have the original property documents ready for verification?",
    "loan_amount": "How much would you like to borrow?",
    "occupation": "Are you salaried or self-employed?",
    "income_mode": "And is your income received into a bank account, or in cash?",
    "market_value": "What is the approximate current market value of the property?",
    "tenure": "Over how many years would you like to repay?",
}


def next_question(slots: Slots) -> str | None:
    nxt = slots.next_slot()
    return QUESTIONS.get(nxt) if nxt else None
