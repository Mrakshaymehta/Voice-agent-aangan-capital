"""The 7-point eligibility state machine.

The conversation is a slot-filling problem. We keep the seven data points as
explicit slots and reconstruct state from whatever the customer has shared so
far. This is what makes out-of-order answers, no-repeat questions, and the
handoff gate reliable — the model is not asked to "remember"; we track it.

Slot order below is also the default question order (the assignment's order).
`occupation` + `income_mode` together are ONE of the seven points.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Canonical question order (assignment order).
SLOT_ORDER = [
    "property_type",
    "ownership",
    "documents",
    "loan_amount",
    "occupation",
    "income_mode",
    "market_value",
    "tenure",
]

# The seven compliance points (occupation + income is a single point).
POINTS: dict[str, list[str]] = {
    "property_type": ["property_type"],
    "ownership": ["ownership"],
    "documents": ["documents"],
    "loan_amount": ["loan_amount"],
    "occupation_income": ["occupation", "income_mode"],
    "market_value": ["market_value"],
    "tenure": ["tenure"],
}

# Fields where a single misheard transcript must NOT disqualify — confirm first.
CRITICAL = {"property_type", "ownership", "documents", "occupation", "income_mode"}

HUMAN = {
    "property_type": "property type",
    "ownership": "ownership",
    "documents": "original documents",
    "loan_amount": "loan amount",
    "occupation": "occupation",
    "income_mode": "income mode",
    "market_value": "market value",
    "tenure": "tenure",
}

# Values that count as a resolved answer for completeness purposes.
_RESOLVED = {
    "property_type": {"residential", "commercial", "industrial", "agricultural"},
    "ownership": {"sole", "joint", "non_owner"},
    "documents": {"originals_ready", "not_available", "pledged_with_bank"},
    "occupation": {"salaried", "self_employed", "other"},
    "income_mode": {"bank", "cash"},
}


@dataclass
class Slots:
    """Mutable state for one call."""

    values: dict[str, Any] = field(default_factory=dict)
    confirmed: set[str] = field(default_factory=set)
    flags: dict[str, bool] = field(default_factory=dict)
    accepted_cap: bool = False
    declined: bool = False

    # -- writes -------------------------------------------------------------
    def set(self, name: str, value: Any, confirmed: bool = True) -> None:
        if name not in SLOT_ORDER:
            raise KeyError(f"unknown slot {name!r}")
        self.values[name] = value
        if confirmed:
            self.confirmed.add(name)
        else:
            self.confirmed.discard(name)

    def set_flag(self, name: str, value: bool = True) -> None:
        self.flags[name] = value

    def add_flags(self, flags: dict[str, bool]) -> None:
        for k, v in (flags or {}).items():
            self.flags[k] = bool(v)

    def confirm(self, name: str) -> None:
        if name in self.values:
            self.confirmed.add(name)

    def accept_cap(self, cap: int) -> None:
        self.values["loan_amount"] = cap
        self.confirmed.add("loan_amount")
        self.accepted_cap = True

    def accept_tenure(self, years: int) -> None:
        self.values["tenure"] = years
        self.confirmed.add("tenure")

    # -- reads --------------------------------------------------------------
    def value(self, name: str) -> Any:
        return self.values.get(name)

    def is_confirmed(self, name: str) -> bool:
        return name in self.confirmed

    def resolved(self, name: str) -> bool:
        if name not in self.values or self.values[name] is None:
            return False
        v = self.values[name]
        if name == "loan_amount":
            return isinstance(v, int) and v > 0
        if name == "tenure":
            return isinstance(v, int) and v > 0
        if name == "market_value":
            return (isinstance(v, int) and v > 0) or v == "unknown"
        return v in _RESOLVED.get(name, set())

    def missing(self) -> list[str]:
        return [name for name in SLOT_ORDER if not self.resolved(name)]

    def is_complete(self) -> bool:
        return not self.missing()

    def next_slot(self) -> str | None:
        missing = self.missing()
        return missing[0] if missing else None

    def point_status(self) -> dict[str, bool]:
        """Which of the seven points are fully answered (for the dashboard)."""
        return {
            point: all(self.resolved(f) for f in fields)
            for point, fields in POINTS.items()
        }

    def answered_points(self) -> int:
        return sum(1 for done in self.point_status().values() if done)

    def snapshot(self) -> dict:
        return {
            "values": dict(self.values),
            "confirmed": sorted(self.confirmed),
            "flags": dict(self.flags),
            "missing": self.missing(),
            "next_slot": self.next_slot(),
            "complete": self.is_complete(),
            "points": self.point_status(),
            "answered_points": self.answered_points(),
        }
