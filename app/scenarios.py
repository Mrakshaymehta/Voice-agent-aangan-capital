"""Canned conversations used by the CLI demo, tests and browser Studio."""
from __future__ import annotations

SCRIPTS: dict[str, list[str]] = {
    "happy": [
        "haan bol raha hoon", "it's a flat in Pune", "joint with my wife",
        "yes I have the originals", "I need sixty lakh", "I am self employed",
        "money comes to my bank", "around one crore", "ten years",
    ],
    "cash": [
        "haan", "residential flat", "sole owner", "originals are ready",
        "I need fifty lakh", "self employed", "my income comes in cash",
    ],
    "transfer": [
        "haan", "residential", "I already have a loan on this property",
    ],
    "overcap": [
        "haan", "commercial shop", "sole", "documents ready",
        "I want one crore", "yes seventy five is fine", "self employed",
        "bank account", "around two crore", "twenty years", "yes fifteen is fine",
    ],
    "agri": [
        "haan", "it's agricultural land", "no it is farm land", "sole owner",
    ],
}
