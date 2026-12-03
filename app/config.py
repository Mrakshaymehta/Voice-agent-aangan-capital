"""Central configuration, loaded from environment / .env."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # dotenv optional
    pass

ROOT = Path(__file__).resolve().parent.parent

# ---- Voice: Sarvam STT/TTS ----
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()

# ---- Bolna (agent orchestration + calls) ----
BOLNA_API_KEY = os.getenv("BOLNA_API_KEY", "").strip()
BOLNA_AGENT_ID = os.getenv("BOLNA_AGENT_ID", "").strip()
BOLNA_AGENT_ID_HI = os.getenv("BOLNA_AGENT_ID_HI", "").strip()
BOLNA_AGENT_ID_EN = os.getenv("BOLNA_AGENT_ID_EN", "").strip()
BOLNA_PARENT_AGENT_ID = os.getenv("BOLNA_PARENT_AGENT_ID", "").strip()
BOLNA_LLM_PROVIDER = os.getenv("BOLNA_LLM_PROVIDER", "openai").strip()
BOLNA_LLM_MODEL = os.getenv("BOLNA_LLM_MODEL", "gpt-4o-mini").strip()

# ---- Telephony (optional; left blank when there are no Vobiz credits) ----
VOBIZ_AUTH_ID = os.getenv("VOBIZ_AUTH_ID", "").strip()
VOBIZ_AUTH_TOKEN = os.getenv("VOBIZ_AUTH_TOKEN", "").strip()
VOBIZ_CALLER_ID = os.getenv("VOBIZ_CALLER_ID", "").strip()

# ---- Public URL for Bolna tool/observer webhooks ----
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").strip().rstrip("/")

# ---- Local store for the call-log dashboard ----
DB_PATH = os.getenv("DB_PATH", str(ROOT / "data" / "aangan.db")).strip()

# ---- Demo data: off by default so testing starts from an empty call log ----
SEED_DEMO = os.getenv("SEED_DEMO", "0").strip().lower() in ("1", "true", "yes", "on")


def has_sarvam() -> bool:
    return bool(SARVAM_API_KEY)


def has_bolna() -> bool:
    return bool(BOLNA_API_KEY)


def agent_for(language: str) -> str:
    if str(language or "").lower().startswith("hi"):
        return BOLNA_AGENT_ID_HI or BOLNA_AGENT_ID
    return BOLNA_AGENT_ID_EN or BOLNA_AGENT_ID


def has_agent() -> bool:
    return bool(BOLNA_API_KEY and (BOLNA_AGENT_ID or BOLNA_AGENT_ID_HI or BOLNA_AGENT_ID_EN))


def has_telephony() -> bool:
    return bool(VOBIZ_AUTH_ID and VOBIZ_AUTH_TOKEN)
