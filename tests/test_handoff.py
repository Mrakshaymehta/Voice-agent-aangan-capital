"""Handoff-gate and out-of-order / no-repeat tests."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.tools import Session, dispatch  # noqa: E402

ALL = dict(
    property_type="residential", ownership="sole", documents="originals_ready",
    loan_amount=5_000_000, occupation="salaried", income_mode="bank",
    market_value=8_000_000, tenure=10,
)


def test_handoff_only_when_all_seven_answered():
    s = Session()
    s.record({k: v for k, v in ALL.items() if k != "tenure"})
    assert s.last.status == "in_progress"
    assert s.last.next_slot == "tenure"
    s.record({"tenure": 10})
    assert s.last.status == "qualified"


def test_no_reask_of_answered_slot():
    s = Session()
    s.record({"property_type": "commercial"})
    assert s.last.next_slot == "ownership"
    # answering ownership should NOT bring property_type back
    s.record({"ownership": "joint"})
    assert s.last.next_slot == "documents"


def test_out_of_order_does_not_reask():
    s = Session()
    s.record({"tenure": 8})  # answered last question first
    assert "tenure" not in s.slots.missing()
    assert s.last.next_slot == "property_type"


def test_market_value_unknown_counts_as_answered():
    s = Session()
    s.record({**ALL, "market_value": "unknown"})
    assert s.last.status == "qualified"


def test_not_interested_closes_call():
    s = Session()
    s.respond("I'm not interested, please don't call again")
    assert s.last.status == "closed"
    assert s.last.reason_code == "NOT_INTERESTED"


def test_busy_requests_callback_and_closes():
    s = Session()
    s.respond("I am busy right now, call me later")
    assert s.last.status == "closed"
    assert s.last.reason_code == "CALLBACK"


def test_retired_other_occupation_is_disqualified():
    s = Session()
    s.record({**ALL, "occupation": "other"})
    assert s.last.status == "disqualified"
    assert s.last.reason_code == "DISQ_OCCUPATION"


def test_amount_and_tenure_in_one_sentence():
    s = Session()
    s.respond("I need 60 lakh for 10 years")
    assert s.slots.value("loan_amount") == 6_000_000
    assert s.slots.value("tenure") == 10  # not 60


def test_cap_accept_without_the_word_yes():
    s = Session()
    s.record({**ALL, "loan_amount": 10_000_000})
    assert s.last.status == "negotiation"
    s.respond("75 lakh is fine")
    assert s.last.status == "qualified"


def test_record_slot_tool_accepts_market_unknown_phrase():
    s = Session()
    r = dispatch("record_slot", {"slot": "market_value", "value": "don't know"}, s)
    assert r["ok"] is True
    assert s.slots.value("market_value") == "unknown"
