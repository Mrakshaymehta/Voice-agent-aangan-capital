"""Sarvam integration — Bulbul TTS + Saarika STT (Indian-language voice).

Powers the browser Studio's spoken replies (and is reusable by the phone path).
Degrades gracefully: if SARVAM_API_KEY is unset or the API errors, callers fall
back to text-only. This needs no telephony provider and no Vobiz credits.
"""
from __future__ import annotations

import httpx

from . import config

_BASE = "https://api.sarvam.ai"
_TTS_CHAR_LIMIT = 1500

LANG_MAP = {
    "english": "en-IN", "hindi": "hi-IN", "hinglish": "hi-IN",
    "en": "en-IN", "hi": "hi-IN",
}
DEFAULT_SPEAKER = "priya"


def lang_code(language: str | None) -> str:
    return LANG_MAP.get((language or "english").lower(), "en-IN")


def available() -> bool:
    return config.has_sarvam()


def tts(text: str, language: str = "English", speaker: str = DEFAULT_SPEAKER,
        pace: float = 0.97) -> dict:
    """Return {'ok','audio_base64','mime'} for spoken audio of `text`."""
    if not available():
        return {"ok": False, "error": "SARVAM_API_KEY not set"}
    clean = (text or "").strip()[:_TTS_CHAR_LIMIT]
    if not clean:
        return {"ok": False, "error": "empty text"}
    try:
        r = httpx.post(
            f"{_BASE}/text-to-speech",
            headers={"api-subscription-key": config.SARVAM_API_KEY,
                     "Content-Type": "application/json"},
            json={
                "text": clean,
                "target_language_code": lang_code(language),
                "speaker": speaker,
                "model": "bulbul:v3",
                "pace": pace,
                "enable_preprocessing": True,
            },
            timeout=25.0,
        )
        if r.status_code >= 400:
            return {"ok": False, "error": f"sarvam {r.status_code}: {r.text[:200]}"}
        audios = (r.json() or {}).get("audios") or []
        if not audios:
            return {"ok": False, "error": "no audio returned"}
        return {"ok": True, "audio_base64": audios[0], "mime": "audio/wav"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def stt(audio_base64: str, language: str = "English") -> dict:
    """Transcribe base64 audio via Saarika. Returns {'ok','transcript'}."""
    if not available():
        return {"ok": False, "error": "SARVAM_API_KEY not set"}
    try:
        import base64

        audio_bytes = base64.b64decode(audio_base64)
        r = httpx.post(
            f"{_BASE}/speech-to-text",
            headers={"api-subscription-key": config.SARVAM_API_KEY},
            files={"file": ("audio.wav", audio_bytes, "audio/wav")},
            data={"model": "saarika:v2.5", "language_code": lang_code(language)},
            timeout=40.0,
        )
        if r.status_code >= 400:
            return {"ok": False, "error": f"sarvam {r.status_code}: {r.text[:200]}"}
        return {"ok": True, "transcript": r.json().get("transcript", "")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
