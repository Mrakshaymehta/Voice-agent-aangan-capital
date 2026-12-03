"""Prompt assembly.

The canonical prompt text lives in `prompts/system_prompt.md` (the file you paste
into Bolna/Retell and submit). This module fills the runtime variables.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from . import knowledge

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "system_prompt.md"

DEFAULTS = {
    "company_name": "Aangan Capital",
    "customer_name": "Customer",
    "agent_name": "Aarohi",
    "agent_gender": "female",
    "current_date": "",
    "current_day": "",
    "current_time": "",
    "language_to_speak": "English",
    "additional_context_from_rag": "",
    "conversation_history": "(none yet)",
    "customer_utterance": "(call just connected)",
}

_FIELDS = list(DEFAULTS.keys())


def raw_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def system_prompt(**overrides) -> str:
    """Return the prompt with variables filled. Unknown placeholders stay as-is."""
    now = datetime.now()
    computed = {
        "current_date": now.strftime("%d %B %Y"),
        "current_day": now.strftime("%A"),
        "current_time": now.strftime("%I:%M %p"),
        "additional_context_from_rag": knowledge.context_block(),
    }
    values = {**DEFAULTS, **computed, **overrides}
    text = raw_prompt()
    for key in _FIELDS:
        text = text.replace("{" + key + "}", str(values.get(key, "")))
    return text


def language_options() -> list[str]:
    return ["English", "Hindi"]
