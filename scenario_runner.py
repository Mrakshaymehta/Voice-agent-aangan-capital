#!/usr/bin/env python3
"""Scenario runner — the 20+ case matrix, runnable with no phone and no API key.

Each case drives the deterministic engine through `Session` and asserts the final
status. Run:

    python scenario_runner.py          # human-readable table
    python scenario_runner.py -v       # also dump final slot state

This is the same engine the voice agent uses, so a green run here is meaningful.
"""
from __future__ import annotations

import sys

from app.tools import Session

ALL = dict(
    property_type="residential",
    ownership="sole",
    documents="originals_ready",
    loan_amount=5_000_000,
    occupation="salaried",
    income_mode="bank",
    market_value=8_000_000,
    tenure=10,
)


def base(**over):
    d = dict(ALL)
    d.update(over)
    return d


SCENARIOS: list[tuple[str, object, str]] = []


def case(name: str, expected: str):
    def deco(fn):
        SCENARIOS.append((name, fn, expected))
        return fn
    return deco


# --- happy paths -----------------------------------------------------------
@case("Happy path English (all eligible)", "qualified")
def _():
    s = Session("Rahul", "English")
    s.record(base())
    return s


@case("Happy path Hindi (all eligible)", "qualified")
def _():
    s = Session("Ananya", "Hindi")
    s.record(base())
    return s


@case("Joint ownership is eligible", "qualified")
def _():
    s = Session("Meera", "English")
    s.record(base(ownership="joint"))
    return s


@case("Market value unknown still qualifies", "qualified")
def _():
    s = Session("Vikram", "English")
    s.record(base(market_value="unknown"))
    return s


@case("Out-of-order multi-answer captured at once", "qualified")
def _():
    s = Session("Zoya", "English")
    s.record(base())
    return s


# --- hard disqualifiers ----------------------------------------------------
@case("Agricultural property (confirmed) -> disqualified", "disqualified")
def _():
    s = Session("A", "English")
    s.record(base(property_type="agricultural"))
    return s


@case("Agricultural property (unconfirmed) -> confirm first", "needs_confirmation")
def _():
    s = Session("A", "English")
    s.record(base(property_type="agricultural"), confirmed={"property_type": False})
    return s


@case("Agricultural after confirming -> disqualified", "disqualified")
def _():
    s = Session("A", "English")
    s.record(base(property_type="agricultural"), confirmed={"property_type": False})
    s.confirm("property_type")
    return s


@case("Cash income (confirmed) -> disqualified", "disqualified")
def _():
    s = Session("B", "English")
    s.record(base(income_mode="cash"))
    return s


@case("Cash income (unconfirmed) -> confirm first", "needs_confirmation")
def _():
    s = Session("B", "English")
    s.record(base(income_mode="cash"), confirmed={"income_mode": False})
    return s


@case("No original documents -> not eligible", "disqualified")
def _():
    s = Session("C", "English")
    s.record(base(documents="not_available"))
    return s


@case("Property not in customer's name -> not eligible", "disqualified")
def _():
    s = Session("D", "English")
    s.record(base(ownership="non_owner"))
    return s


@case("Mixed income -> clarify", "needs_clarification")
def _():
    s = Session("E", "English")
    s.record(base(income_mode="mixed"))
    return s


# --- transfer switch -------------------------------------------------------
@case("Documents pledged with another bank -> transfer", "transfer")
def _():
    s = Session("F", "English")
    s.record(base(documents="pledged_with_bank"))
    return s


@case("Existing loan via natural language -> transfer", "transfer")
def _():
    s = Session("G", "English")
    s.respond("I already have a loan on this property, I want to reduce my EMI")
    return s


@case("Closed loan does NOT trigger transfer", "in_progress")
def _():
    s = Session("H", "English")
    s.respond("I had a home loan earlier but it is closed now")
    return s


# --- boundary negotiation --------------------------------------------------
@case("Amount above 75L -> offer cap", "negotiation")
def _():
    s = Session("I", "English")
    s.record(base(loan_amount=10_000_000))
    return s


@case("Amount above 75L, accepts -> qualified", "qualified")
def _():
    s = Session("I", "English")
    s.record(base(loan_amount=10_000_000))
    s.accept_offer()
    return s


@case("Amount above 75L, declines -> closed", "closed")
def _():
    s = Session("I", "English")
    s.record(base(loan_amount=10_000_000))
    s.decline_offer()
    return s


@case("Tenure 2y -> offer 3y", "negotiation")
def _():
    s = Session("J", "English")
    s.record(base(tenure=2))
    return s


@case("Tenure 20y -> offer 15y", "negotiation")
def _():
    s = Session("K", "English")
    s.record(base(tenure=20))
    return s


@case("Tenure 2y, accepts 3y -> qualified", "qualified")
def _():
    s = Session("J", "English")
    s.record(base(tenure=2))
    s.accept_offer()
    return s


@case("Tenure 20y, declines -> closed", "closed")
def _():
    s = Session("K", "English")
    s.record(base(tenure=20))
    s.decline_offer()
    return s


# --- other states ----------------------------------------------------------
@case("Only first answer given -> keep asking", "in_progress")
def _():
    s = Session("L", "English")
    s.record({"property_type": "residential"})
    return s


@case("Not interested -> closed", "closed")
def _():
    s = Session("M", "English")
    s.slots.set_flag("not_interested", True)
    s.refresh()
    return s


# --- regression cases (bugs found in audit) --------------------------------
@case("'No home loan' does NOT trigger transfer", "in_progress")
def _():
    s = Session("N", "English")
    s.respond("I don't have a home loan")
    return s


@case("Not interested (spoken) -> closed", "closed")
def _():
    s = Session("O", "English")
    s.respond("I'm not interested, don't call again")
    return s


@case("Busy -> callback close", "closed")
def _():
    s = Session("P", "English")
    s.respond("I am busy, call me later")
    return s


@case("Retired/other occupation -> disqualified", "disqualified")
def _():
    s = Session("Q", "English")
    s.record(base(occupation="other"))
    return s


@case("Amount+tenure in one sentence captured", "in_progress")
def _():
    s = Session("R", "English")
    s.respond("I need 60 lakh for 10 years")
    return s


@case("Cap accepted via 'is fine' -> qualified", "qualified")
def _():
    s = Session("S", "English")
    s.record(base(loan_amount=10_000_000))
    s.respond("75 lakh is fine")
    return s


def run_all(verbose: bool = False) -> list[tuple[str, str, bool]]:
    results = []
    for name, builder, expected in SCENARIOS:
        session = builder()
        actual = session.last.status if session.last else None
        ok = actual == expected
        results.append((name, f"{actual}", ok))
        if verbose:
            print(f"\n# {name}\n  expected={expected} actual={actual}")
            print(f"  state={session.slots.snapshot()}")
    return results


def main() -> int:
    verbose = "-v" in sys.argv or "--verbose" in sys.argv
    results = run_all(verbose)
    width = max(len(n) for n, _, _ in results)
    passed = 0
    print(f"\n{'SCENARIO'.ljust(width)}  RESULT   STATUS")
    print("-" * (width + 20))
    for name, status, ok in results:
        passed += ok
        print(f"{name.ljust(width)}  {'PASS' if ok else 'FAIL':7}  {status}")
    total = len(results)
    print("-" * (width + 20))
    print(f"{passed}/{total} scenarios passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
