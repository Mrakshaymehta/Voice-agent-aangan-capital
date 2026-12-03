# Prompt Changelog

Working log of the system-prompt changes made while building and testing the
Aangan Capital LAP voice agent. Each entry records **what changed**, **why**, and
**what the test calls showed**. The final prompt is
[`prompts/system_prompt.md`](prompts/system_prompt.md).

> This is the prompt history, not the one-page human note. The human note should
> be written in your own words for the submission.

---

## Final state (v5)

- Prompt: `prompts/system_prompt.md` (266 lines, 10 sections).
- Welcome: identity-first, no loan details before confirming the person.
- Point 5: occupation and income mode are asked as **two separate questions**.
- Handoff: blocked until **all seven** points are answered and pass.
- Hangup: **no automatic completion-check hangup**. The call ends on silence
  (10 s), max duration (300 s), or the customer hanging up.
- Live agents: Bolna `openai/gpt-4o-mini`, Deepgram `nova-3`, Sarvam
  `bulbul:v3` / `priya`.

---

## v1 — Initial prompt

**Added**

- Role and persona: Aarohi from Aangan Capital, female, warm and brief.
- Hard rules: speak only the call language, 1–3 short sentences, one question at
  a time, no invented rates, no sensitive document requests, no approval
  promises, honest about being an AI.
- Silent 7-point tracking: property type, ownership, documents, loan amount,
  occupation + income, market value, tenure.
- Eligibility table and decision logic: transfer, disqualification, amount cap,
  tenure boundary, handoff, callback, not interested.
- English and Hindi tone targets, gendered Hindi examples.
- STT robustness: confirm critical mishears, reprompt twice, then offer callback.

**Why**

The assignment's core requirement: run the 7-point check and apply the business
rules exactly.

---

## v2 — Identity-first welcome

**Changed**

- Welcome now confirms the person **before** mentioning the offer:
  - EN: "Hello, am I speaking with {customer_name}? This is Aarohi from Aangan
    Capital. Is this a good time for a quick two-minute call?"
  - HI: "नमस्ते, क्या मेरी बात {customer_name} जी से हो रही है? मैं Aangan Capital
    से Aarohi बोल रही हूँ। क्या अभी दो मिनट बात कर सकती हूँ?"

**Why**

The earlier opening revealed the loan offer before confirming the person. A
relative or wrong number could hear financial details. The new opening verifies
identity first and only then pitches.

---

## v3 — Split occupation and income into two questions

**Changed**

- Added hard rule #9: ask occupation and income mode separately; never assume or
  merge them.
- Split point 5 in the silent tracker into two facts:
  - occupation: salaried / self-employed / neither;
  - income mode: bank / cash.
- Added a handoff gate: before the handoff line, silently confirm all seven
  points are known; if occupation is unknown, ask it first.
- Added EN/HI example questions and anti-patterns ("don't merge", "don't hand off
  with occupation unknown").

**Why**

The agent was merging the two facts into one question ("are you salaried or
self-employed, and does your income come through a bank?"). That lets a
bank-income answer hide an unknown occupation. The assignment treats them as one
eligibility point but two distinct facts, so both must be asked.

**Test evidence**

- Early calls showed the merged question and a bank-income answer being accepted
  as if it also answered occupation. The split removes that ambiguity.

---

## v4 — Terminal closing lines and automatic hangup (later reverted)

**Added**

- Section 5B "Ending the call promptly" with ready-made closing lines for
  handoff, disqualification, transfer, not interested, and callback.
- Bolna task config:
  - `hangup_after_LLMCall: true`
  - `call_cancellation_prompt` (terminal-only criteria)
  - `call_hangup_message: {"en": "Thank you. Goodbye.", "hi": "धन्यवाद। अलविदा।"}`
  - `hangup_after_silence: 6`
  - `call_terminate: 180`

**Why**

Calls were not ending after a terminal line. The agent sometimes added "you're
welcome, have a great day" after the disqualification line, which sounded like
the conversation was still open.

**What the test calls showed**

| Call | Scenario | Observation |
|---|---|---|
| 7 | Disqualification (no original documents) | Agent disqualified correctly, then replied "You're welcome! ... Have a great day!" after the terminal line. |
| 8 | English, no user turn | Ended after 17 s with only the welcome and "Thank you. Goodbye." The 6 s silence timer was too aggressive. |
| 9 | English, property type only | Agent said the handoff line after only "residential", then the completion-check hung up. It skipped the rest of the checklist. |

**Conclusion**

The ready-made closing-line list plus the automatic completion-check hangup made
the agent **too eager**: it jumped to the handoff line and disconnected before
the 7-point check was complete. The 6 s silence timer also ended calls before the
customer could answer.

---

## v5 — Revert the hangup changes (current)

**Changed**

- Removed section 5B and the extra "say nothing else" line from the prompt.
- Set `hangup_after_LLMCall: false`, `call_cancellation_prompt: null`,
  `call_hangup_message: null`.
- Restored `hangup_after_silence: 10` and `call_terminate: 300`.
- Kept v2 (identity-first welcome) and v3 (occupation/income split).
- Removed the hangup constants from `scripts/create_bolna_agent.py` so a fresh
  agent is created with the same reverted config.

**Why**

The previous behavior was better: the agent completed the checklist and the
customer ended the call. The automatic hangup caused premature endings and a
premature handoff. Reverting removed the regression while keeping the two fixes
that mattered (identity-first welcome and the occupation/income split).

**Verification**

- Both live agents were compared against the pre-hangup backup: welcome, prompt,
  task config, tools config, and guardrails all match.
- `python -m pytest -q` → **51 passed**.
- `python scenario_runner.py` → **31/31 scenarios passed**.

---

## Test evidence summary

| Call | Language | Result | Used for |
|---|---|---|---|
| 5 | English | Complete 7-point happy path, handoff | English happy-path evidence |
| 6 | Hindi | Complete 7-point happy path, handoff | Hindi (mandatory) evidence |
| 7 | English | Disqualification on no original documents | Disqualification evidence |
| 9 | English | Premature handoff after one point | Regression that led to the v5 revert |
| 10 | English | STT errors ("thirty inch", "sixty legs", "salil") handled with clarification | Edge/STT evidence |

Recordings are Bolna-hosted public MP3 URLs
(`telephony_data.recording_url`). Transcripts are stored in the dashboard and
can be shared through the public dashboard link.

---

## What I would change next

- Add a lightweight pre-response check that makes the handoff gate harder to
  skip, without adding a second hangup mechanism.
- Move from `gpt-4o-mini` to a stronger instruction-following model if early
  handoffs recur.
- Add an automated regression run over recorded calls.
- Add a post-call extractor to fill any slots the transcript left ambiguous.

---

## Prompt variables

The prompt is assembled by `app/prompts.py` with these values:

`company_name`, `customer_name`, `agent_name`, `agent_gender`, `current_date`,
`current_day`, `current_time`, `language_to_speak`,
`additional_context_from_rag`, `conversation_history`, `customer_utterance`.

For the Bolna agent, `customer_name`, `current_day`, `current_date`, and
`current_time` stay as `{placeholders}` and are filled per call from `user_data`.
