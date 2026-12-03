#!/usr/bin/env python3
"""Verify the Sarvam + Bolna credentials in .env.

    python scripts/check_services.py          # keys + Bolna auth (free)
    python scripts/check_services.py --tts    # also generate a tiny Sarvam TTS clip
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, sarvam  # noqa: E402

BASE = "https://api.bolna.ai"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tts", action="store_true", help="also test Sarvam text-to-speech")
    args = ap.parse_args()

    print("SARVAM_API_KEY:", "set" if config.has_sarvam() else "MISSING")
    print("BOLNA_API_KEY :", "set" if config.has_bolna() else "MISSING")
    print("agent ids     :", {
        "hi": config.BOLNA_AGENT_ID_HI or None,
        "en": config.BOLNA_AGENT_ID_EN or None,
        "default": config.BOLNA_AGENT_ID or None,
    })
    print("telephony     :", "configured" if config.has_telephony() else "off (fine)")

    if config.has_bolna():
        try:
            r = httpx.get(
                f"{BASE}/v2/agent/all",
                headers={"Authorization": f"Bearer {config.BOLNA_API_KEY}"},
                timeout=20.0,
            )
            ok = r.status_code < 400
            if ok:
                data = r.json()
                agents = data if isinstance(data, list) else data.get("agents", data)
                n = len(agents) if isinstance(agents, list) else "?"
                print(f"Bolna auth    : OK ({r.status_code}), agents visible: {n}")
            else:
                print(f"Bolna auth    : FAILED ({r.status_code}) {r.text[:200]}")
        except Exception as exc:
            print("Bolna auth    : ERROR", exc)

    if args.tts:
        if not config.has_sarvam():
            print("Sarvam TTS    : skipped (no key)")
        else:
            res = sarvam.tts("नमस्ते, यह Aangan Capital की ओर से एक छोटा परीक्षण है।", "Hindi")
            if res.get("ok"):
                print(f"Sarvam TTS    : OK, audio base64 chars: {len(res.get('audio_base64', ''))}")
            else:
                print("Sarvam TTS    : FAILED", res.get("error"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
