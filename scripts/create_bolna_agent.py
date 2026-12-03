#!/usr/bin/env python3
"""Create the Aangan Capital LAP agent on Bolna (v2 API) and save its ID.

Uses Sarvam for TTS/STT, so it works with just SARVAM_API_KEY + BOLNA_API_KEY.
No Vobiz/telephony credits are required to create the agent.

    python scripts/create_bolna_agent.py --language Hindi
    python scripts/create_bolna_agent.py --language English

On success the agent id is written to .env as BOLNA_AGENT_ID_HI / _EN.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, prompts  # noqa: E402

BASE = "https://api.bolna.ai"

def _welcome(language: str) -> str:
    if language.lower().startswith("hi"):
        return ("नमस्ते, क्या मेरी बात {customer_name} जी से हो रही है? मैं Aangan Capital से Aarohi "
                "बोल रही हूँ। क्या अभी दो मिनट बात कर सकती हूँ?")
    return ("Hello, am I speaking with {customer_name}? This is Aarohi from Aangan Capital. "
            "Is this a good time for a quick two-minute call?")


def build_payload(language: str, provider: str, model: str) -> dict:
    hi = language.lower().startswith("hi")
    # Keep runtime values as {placeholders} so they can be filled per call via
    # user_data; everything else (company, agent, gender, knowledge) is filled.
    system_prompt = prompts.system_prompt(
        customer_name="{customer_name}",
        current_day="{current_day}",
        current_date="{current_date}",
        current_time="{current_time}",
        language_to_speak=language,
    )
    return {
        "agent_config": {
            "agent_name": f"Aangan Capital LAP ({'Hindi' if hi else 'English'})",
            "agent_welcome_message": _welcome(language),
            "agent_type": "other",
            "tasks": [
                {
                    "task_type": "conversation",
                    "tools_config": {
                        "llm_agent": {
                            "agent_type": "simple_llm_agent",
                            "agent_flow_type": "streaming",
                            "llm_config": {
                                "provider": provider,
                                "model": model,
                                "max_tokens": 260,
                                "temperature": 0.5,
                            },
                        },
                        "synthesizer": {
                            "provider": "sarvam",
                            "provider_config": {
                                "voice": "priya",
                                "voice_id": "priya",
                                "language": "hi-IN" if hi else "en-IN",
                                "model": "bulbul:v3",
                                "pace": 0.97,
                                "enable_preprocessing": True,
                            },
                            "stream": True,
                            "buffer_size": 40,
                            "audio_format": "wav",
                        },
                        "transcriber": {
                            "provider": "deepgram",
                            "model": "nova-3",
                            "language": "multi-hi" if hi else "en",
                            "stream": True,
                            "encoding": "linear16",
                            "sampling_rate": 16000,
                            "endpointing": 500,
                        },
                        "input": {"provider": "plivo", "format": "wav"},
                        "output": {"provider": "plivo", "format": "wav"},
                        "api_tools": None,
                    },
                    "toolchain": {
                        "execution": "parallel",
                        "pipelines": [["transcriber", "llm", "synthesizer"]],
                    },
                    "task_config": {
                        "hangup_after_silence": 10,
                        "call_terminate": 300,
                        "hangup_after_LLMCall": False,
                        "call_cancellation_prompt": None,
                        "call_hangup_message": None,
                    },
                }
            ],
            "calling_guardrails": {"call_start_hour": 9, "call_end_hour": 21},
        },
        "agent_prompts": {"task_1": {"system_prompt": system_prompt}},
    }


def save_agent_id(language: str, agent_id: str) -> None:
    key = "BOLNA_AGENT_ID_HI" if language.lower().startswith("hi") else "BOLNA_AGENT_ID_EN"
    path = ROOT / ".env"
    lines = path.read_text().splitlines()
    found = False
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = f"{key}={agent_id}"
            found = True
    if not found:
        lines.append(f"{key}={agent_id}")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--language", default="Hindi", choices=["Hindi", "English", "hi", "en"])
    ap.add_argument("--provider", default=config.BOLNA_LLM_PROVIDER)
    ap.add_argument("--model", default=config.BOLNA_LLM_MODEL)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    language = "Hindi" if args.language.lower().startswith("hi") else "English"

    if not config.has_bolna():
        print("BOLNA_API_KEY missing in .env")
        return 1

    payload = build_payload(language, args.provider, args.model)
    if args.dry_run:
        import json

        print(json.dumps(payload, ensure_ascii=False, indent=2)[:1200])
        return 0

    try:
        r = httpx.post(
            f"{BASE}/v2/agent",
            headers={"Authorization": f"Bearer {config.BOLNA_API_KEY}",
                     "Content-Type": "application/json"},
            json=payload, timeout=45.0,
        )
    except Exception as exc:
        print("request failed:", exc)
        return 1

    print("HTTP", r.status_code)
    if r.status_code >= 400:
        print(r.text[:1500])
        return 1
    data = r.json()
    agent_id = data.get("agent_id") or data.get("id")
    print("agent_id:", agent_id, "| state:", data.get("state") or data.get("status"))
    if agent_id:
        save_agent_id(language, agent_id)
        print(f"saved {language} agent id to .env")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
