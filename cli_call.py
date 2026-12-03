#!/usr/bin/env python3
"""Local rule-based call simulator — talk to the Aangan LAP logic with NO phone,
NO API key, NO LLM.

This drives the exact same deterministic engine the voice agent uses. It is a
logic testbed, not the final voice: the real agent's natural phrasing comes from
the system prompt on Bolna. Here you see the decision path clearly.

Usage:
    python cli_call.py                      # English, name "Rahul"
    python cli_call.py --language hi        # Hindi
    python cli_call.py --name "Ananya" --language Hindi
    python cli_call.py --script happy       # run a canned eligible conversation
    python cli_call.py --script cash        # run a cash-income disqualification

Type the customer's replies. Commands: /state to see slots, /quit to exit.
"""
from __future__ import annotations

import argparse
import sys

from app.phrasing import is_hindi, opening, speak
from app.scenarios import SCRIPTS
from app.tools import Session


def run(name: str, language: str, script: list[str] | None) -> int:
    session = Session(customer_name=name, language=language)
    print(f"\n--- CALL CONNECTED: {name} | language={language} | rule-based simulator ---")
    print(f"AGENT: {opening(name, language)}\n")

    feed = list(script) if script else None
    while True:
        if feed is not None:
            if not feed:
                break
            text = feed.pop(0)
            print(f"CUSTOMER: {text}")
        else:
            try:
                text = input("You (customer): ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text in ("/quit", "/q", "/end"):
                break
            if text == "/state":
                print(f"  [state] {session.slots.snapshot()}\n")
                continue

        session.respond(text)
        reply = speak(session, language)
        d = session.last
        print(f"AGENT: {reply}")
        print(f"  [status={d.status} reason={d.reason_code} "
              f"points={session.slots.answered_points()}/7]\n")

        if d.status in ("qualified", "disqualified", "transfer", "closed"):
            break

    print(f"--- CALL ENDED | outcome={session.outcome} ---")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Aangan LAP rule-based call simulator")
    ap.add_argument("--name", default="Rahul")
    ap.add_argument("--language", default="English", choices=["English", "Hindi", "en", "hi"])
    ap.add_argument("--script", choices=list(SCRIPTS), default=None)
    args = ap.parse_args()
    lang = "Hindi" if is_hindi(args.language) else "English"
    script = SCRIPTS[args.script] if args.script else None
    return run(args.name, lang, script)


if __name__ == "__main__":
    sys.exit(main())
