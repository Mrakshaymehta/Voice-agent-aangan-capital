#!/usr/bin/env python3
"""Generate Bolna agent config(s) with the real system prompt embedded.

The prompt lives in prompts/system_prompt.md. Edit it there, then run:
    python build_config.py
to regenerate bolna_agent_config.json (Hindi) and bolna_agent_config_en.json.

Nothing secret is stored here; <PUBLIC_BASE_URL> is replaced at deploy time.
"""
from __future__ import annotations

import json

from app import prompts

TOOLS = [
    {"name": "record_slot", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Record ONE eligibility data point. confirmed=false for an uncertain/garbled "
                    "disqualifying value so the engine asks to confirm before rejecting.",
     "param_template": {"name": "record_slot", "input": {
         "slot": "%(slot)s", "value": "%(value)s", "confirmed": "%(confirmed)s"}}},
    {"name": "get_eligibility_state", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Current slots, missing points, and the eligibility decision.",
     "param_template": {"name": "get_eligibility_state", "input": {}}},
    {"name": "confirm_slot", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Customer confirmed a previously uncertain slot was read correctly.",
     "param_template": {"name": "confirm_slot", "input": {"slot": "%(slot)s"}}},
    {"name": "accept_offer", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Customer accepted the 75L amount cap or the 3y/15y tenure boundary.",
     "param_template": {"name": "accept_offer", "input": {}}},
    {"name": "decline_offer", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Customer declined the amount cap or tenure boundary.",
     "param_template": {"name": "decline_offer", "input": {}}},
    {"name": "set_transfer", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Route to the loan-transfer specialist: existing loan/mortgage on the property, "
                    "balance transfer, EMI reduction, top-up, or documents already pledged with a bank.",
     "param_template": {"name": "set_transfer", "input": {"reason": "%(reason)s"}}},
    {"name": "schedule_callback", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Customer is busy now; capture a callback time instead of pushing.",
     "param_template": {"name": "schedule_callback", "input": {"when": "%(when)s"}}},
    {"name": "get_lap_knowledge", "method": "POST", "url": "<PUBLIC_BASE_URL>/aangan/tool",
     "description": "Grounded LAP product answer (rate, fees, LTV, documents, process). Never invent.",
     "param_template": {"name": "get_lap_knowledge", "input": {"query": "%(query)s"}}},
]


def build(language: str, voice: str) -> dict:
    tag = language.lower()
    return {
        "_comment": ("Aangan Capital LAP qualification agent for Bolna. STT/TTS forced to Sarvam "
                     "for Indian languages + code-switch. The agent calls YOUR deterministic tools so "
                     "the phone path matches the local CLI/scenarios exactly. Replace <PUBLIC_BASE_URL> "
                     "and provider IDs. Use Bolna web/browser calling for the free recording demo."),
        "agent_config": {
            "agent_name": f"Aangan Capital - LAP ({tag})",
            "agent_type": "voice",
            "agent_welcome_message": (
                "Namaste! Main Aangan Capital se Aarohi baat kar rahi hoon. Kya abhi do minute baat "
                "kar sakti hoon? Aapke liye ek pre-approved property loan offer ke baare mein hai."
                if language == "Hindi" else
                "Hello! This is Aarohi from Aangan Capital. Is this a good time for a quick "
                "two-minute call about a pre-approved property loan offer?"
            ),
            "_welcome_note": "Agent speaks first (outbound). Confirm the customer's name right after.",
            "tasks": [
                {
                    "task_type": "conversation",
                    "tools_config": {
                        "llm_agent": {
                            "provider": "anthropic",
                            "model": "claude-sonnet-4-5",
                            "max_tokens": 260,
                            "temperature": 0.5,
                            "system_prompt": prompts.system_prompt(language_to_speak=language),
                        },
                        "synthesizer": {
                            "provider": "sarvam",
                            "provider_config": {"voice": voice, "voice_id": voice, "language":
                                                "hi-IN" if language == "Hindi" else "en-IN",
                                                "model": "bulbul:v3", "pace": 0.97,
                                                "enable_preprocessing": True},
                            "stream": True, "buffer_size": 40,
                        },
                        "transcriber": {
                            "provider": "deepgram",
                            "model": "nova-3",
                            "language": "multi-hi" if language == "Hindi" else "en",
                            "stream": True, "endpointing": 500,
                        },
                        "input": {"provider": "vobiz", "format": "wav"},
                        "output": {"provider": "vobiz", "format": "wav"},
                    },
                    "tools": TOOLS,
                    "_observer": {
                        "note": "POST every customer utterance to this URL with {utterance, user_data}. "
                                "Runs deterministic transfer/offer detection server-side and returns an "
                                "'instruction' to inject next turn.",
                        "url": "<PUBLIC_BASE_URL>/aangan/observe",
                    },
                    "toolchain": {"execution": "parallel",
                                  "pipelines": [["transcriber", "llm_agent", "synthesizer"]]},
                }
            ],
            "call_config": {
                "provider": "vobiz",
                "webhook_url": "<PUBLIC_BASE_URL>/webhooks/call-status",
                "hangup_after_silence": 12,
                "call_cancellation_prompt": "If the customer says bye / rakhta hoon, close warmly and end.",
            },
        },
    }


def main() -> None:
    with open("bolna_agent_config.json", "w", encoding="utf-8") as f:
        json.dump(build("Hindi", "priya"), f, ensure_ascii=False, indent=2)
    with open("bolna_agent_config_en.json", "w", encoding="utf-8") as f:
        json.dump(build("English", "priya"), f, ensure_ascii=False, indent=2)
    print("wrote bolna_agent_config.json (Hindi) and bolna_agent_config_en.json (English)")


if __name__ == "__main__":
    main()
