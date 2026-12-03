# Architecture — Aangan Capital LAP Voice Agent

This document explains how the voice agent, the deterministic eligibility engine,
the call-operations dashboard, and the test harness fit together. It is written to
be read alongside the system prompt in [`prompts/system_prompt.md`](prompts/system_prompt.md)
and the change history in [`PROMPT_CHANGELOG.md`](PROMPT_CHANGELOG.md).

---

## 1. Goals and constraints

- Call an existing Aangan Capital customer about a **pre-approved Loan Against
  Property (LAP) offer of up to ₹75,00,000**.
- Run a **7-point eligibility check** in a natural English or Hindi conversation.
- Apply the business rules **exactly**: transfer, disqualification, amount cap,
  tenure boundary, handoff gate, confirm-before-disqualify.
- Work with **imperfect speech-to-text** without embarrassing the customer or
  rejecting them on a single bad transcript.
- Keep the cost near zero: no DLT registration, no paid telephony required for the
  demo path.
- Produce **public recordings and transcripts** for the submission.

The design principle is simple: **the LLM talks, the rules live in code.** The
prompt carries the business logic for the live Bolna agent; the Python engine is
the reference implementation, the offline test harness, and the post-call replay
engine behind the dashboard.

---

## 2. System at a glance

```mermaid
flowchart LR
    subgraph Caller
        P[Phone / Browser mic]
    end

    subgraph Bolna["Bolna (voice orchestration)"]
        STT[Deepgram nova-3 STT]
        LLM[OpenAI gpt-4o-mini + system prompt]
        TTS[Sarvam bulbul:v3 TTS - priya]
    end

    subgraph App["FastAPI control plane"]
        API[app/main.py]
        DASH[dashboard.html]
        STUDIO[studio.html]
        BOLNA[app/bolna.py]
    end

    subgraph Engine["Deterministic engine"]
        SLOTS[slots.py]
        ELIG[eligibility.py]
        PARSE[parsing.py]
        TOOLS[tools.py]
        PHRASE[phrasing.py]
        KNOW[knowledge.py]
    end

    DB[(SQLite data/aangan.db)]

    P <--> STT
    STT --> LLM --> TTS
    TTS <--> P
    App --> Bolna
    Bolna -- post-call transcript / recording --> API
    API --> Engine
    API --> DB
    DASH --> API
    STUDIO --> API
    API --> Bolna
```

Two execution paths share the same rules:

1. **Live voice path (Bolna).** The system prompt is the source of truth for the
   LLM. The agent is prompt-driven, so it works without a public webhook.
2. **Reference path (Python).** `app/tools.Session` drives the same 7-point logic
   for the Studio, CLI, scenario runner, unit tests, and post-call replay.

---

## 3. Components

| Component | Location | Responsibility |
|---|---|---|
| System prompt | `prompts/system_prompt.md` | Role, hard rules, 7 points, decision logic, EN/HI examples, STT robustness, anti-patterns |
| Prompt assembly | `app/prompts.py` | Loads the prompt and fills runtime variables (`customer_name`, date/time, language, RAG context) |
| Bolna client | `app/bolna.py` | Agent/call API, web-call session minting, call fetch |
| FastAPI app | `app/main.py` | Dashboard, Studio, call log, webhooks, TTS/STT, call controls |
| Dashboard | `app/dashboard.html` | Call operations UI: KPIs, filters, 7-point panel, transcript, recording |
| Studio | `app/studio.html` | Clickable text demo with live slot panel and optional Sarvam voice |
| Slot state | `app/slots.py` | 7-point state machine, out-of-order safe, handoff gate |
| Eligibility | `app/eligibility.py` | Deterministic rules, decision order, next question, spoken messages |
| Parsing | `app/parsing.py` | Forgiving normalizers for property, ownership, docs, income, amounts, tenure |
| Tools | `app/tools.py` | `Session` driver + tool dispatch (`record_slot`, `get_eligibility_state`, etc.) |
| Phrasing | `app/phrasing.py` | Decision → spoken line in English and Hindi |
| Knowledge | `app/knowledge.py` | Grounded LAP answers from `data/lap_knowledge.md` |
| Scenarios | `app/scenarios.py` | Canned conversations used by tests and the scenario runner |
| Database | `app/db.py`, `db/schema.sql` | SQLite persistence for customers, calls, turns |
| Agent config | `build_config.py`, `bolna_agent_config*.json` | Regenerate importable Bolna configs from the prompt |
| Scripts | `scripts/` | Key checks, agent creation, outbound calls, demo seeding |
| Tests | `tests/`, `scenario_runner.py` | 51 unit tests + 31-scenario matrix |

---

## 4. Voice pipeline

| Layer | Choice | Notes |
|---|---|---|
| Orchestration | Bolna AI (v2 agent API) | Hosted agent, call lifecycle, recordings |
| STT | Deepgram `nova-3` | `multi-hi` for Hindi/Hinglish, `en` for English, 500 ms endpointing |
| LLM | OpenAI `gpt-4o-mini` | Temperature 0.5, `max_tokens` 260, short spoken turns |
| TTS | Sarvam `bulbul:v3`, voice `priya` | `hi-IN` / `en-IN`, pace 0.97, preprocessing on |
| Telephony | Bolna-hosted (Plivo) | No Vobiz credits required; browser WebRTC is the free path |
| Guardrails | 09:00–21:00 calling window | Configurable in the agent config |

The agent is intentionally **prompt-driven and tool-less** for the submission.
That makes it portable: import the JSON, set the agent IDs, and it runs. The
deterministic engine can still be attached later as a live tool webhook (see
§9) without changing the prompt contract.

---

## 5. Call lifecycle

### Outbound phone call

1. The dashboard or `scripts/make_call.py` creates a customer/call row and asks
   Bolna to place the call (`POST /call`).
2. Bolna streams audio: STT → LLM (system prompt) → TTS → caller.
3. On hangup, Bolna marks the execution `completed`.
4. The dashboard's **Refresh from Bolna** (`POST /api/calls/{id}/refresh`) pulls
   `GET /call/{execution_id}`.
5. The server extracts:
   - `transcript`
   - `telephony_data.recording_url` (public Bolna-hosted MP3)
   - `conversation_duration`, `total_cost`
6. `_ingest_transcript` replays the customer turns through `Session` to rebuild
   the 7-point slots, decision, and outcome.
7. The dashboard renders the transcript, slot panel, decision, and audio player.

### Free browser call

1. `POST /api/bolna/session` mints a short-lived Bolna Web Call session server-side
   (the API key never reaches the browser).
2. The dashboard loads the Bolna Web Call SDK and connects the browser microphone
   over WebRTC.
3. The same post-call refresh path stores the transcript/recording.

---

## 6. Deterministic eligibility engine

### The seven points

| # | Slot | Eligible | Not eligible |
|---|---|---|---|
| 1 | Property type | Residential, Commercial, Industrial | Agricultural / not R-C-I |
| 2 | Ownership | Sole or joint (customer is an owner/co-owner) | Not in the customer's name |
| 3 | Documents | Originals ready | Photocopies only / not available now |
| 4 | Loan amount | ≤ ₹75,00,000 | > ₹75L → offer the cap |
| 5 | Occupation + income mode | Salaried or self-employed **and** bank income | Neither, or cash income |
| 6 | Market value | No rule — record it | — |
| 7 | Tenure | 3–15 years inclusive | Outside → offer the boundary |

Point 5 is one eligibility point but **two questions**: occupation and income mode
are asked and tracked separately.

### Decision order

`transfer` → `disqualified` → `needs_confirmation` → `needs_clarification` →
`negotiation` (amount cap / tenure boundary) → `qualified` → keep asking.

- **Transfer wins first**: existing loan/mortgage on the property, EMI reduction,
  balance transfer, top-up, or documents pledged with a bank. A closed loan does
  not trigger it.
- **Confirm before disqualifying**: a disqualifying value read from a garbled
  transcript asks one neutral confirmation question first.
- **Cap and boundary are offers, not rejections**: > ₹75L offers ₹75L; 2y/20y
  offers 3y/15y. Accept → continue; decline → polite close.
- **Handoff gate**: `qualified` only when all seven points are answered and pass.

### Why a separate engine if the phone agent is prompt-driven?

- It is the **test oracle**: 51 unit tests and 31 scenarios run without a phone,
  API key, or network.
- It is the **post-call replay**: the dashboard reconstructs slots/decision from
  the transcript, so failures are visible even when the live agent did not call
  tools.
- It is **optional live tooling**: attach the `/aangan/tool` webhook and the same
  rules run during the call.

---

## 7. Data model

SQLite (`data/aangan.db`, gitignored) with three tables:

- `customers` — name, phone, language, city, source.
- `calls` — customer, channel, provider call id, status, outcome, reason code,
  decision JSON, slots JSON, duration, cost, recording URL, transcript, summary.
- `turns` — role/text/time for each conversational turn.

The dashboard starts empty (`SEED_DEMO=0`) so real test calls are the only
records. `scripts/seed_demo.py` can load six demo calls for screenshots.

---

## 8. HTTP API surface

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Browser Studio |
| GET | `/studio` | Browser Studio |
| GET | `/dashboard` | Call-operations dashboard |
| GET | `/health` | Health check |
| GET | `/api/services` | Sarvam/Bolna availability |
| POST | `/api/tts`, `/api/stt` | Browser voice helpers |
| POST | `/api/call/start`, `/api/call/say`, `/api/call/scenario/{key}` | Studio session |
| GET | `/api/call/state/{call_id}` | Studio state |
| GET | `/api/stats`, `/api/calls`, `/api/calls/{id}` | Dashboard data |
| POST | `/api/calls/{id}/end` | End a call |
| GET | `/api/customers`, `/api/outcomes` | Reference data |
| POST | `/api/bolna/session` | Mint a free Web Call session |
| GET | `/api/bolna/me` | Bolna account check |
| POST | `/api/calls/{id}/phone-call`, `/api/calls/phone-start` | Outbound phone calls |
| POST | `/api/calls/{id}/provider` | Attach a provider call id |
| POST | `/api/calls/{id}/refresh` | Pull transcript/recording from Bolna |
| POST | `/aangan/tool` | Optional live tool webhook |
| POST | `/aangan/observe` | Optional transcript observer |
| POST | `/webhooks/call-status` | Bolna call-status webhook |

---

## 9. Deployment and configuration

- Python 3.10+ and `pip install -r requirements.txt`.
- Copy `.env.example` to `.env`; fill `SARVAM_API_KEY` and `BOLNA_API_KEY`.
- `./setup.sh` installs dependencies; `./start.sh` runs the FastAPI server.
- `scripts/create_bolna_agent.py --language Hindi|English` creates the Bolna
  agents and writes their IDs to `.env`.
- Optional live tools: set `PUBLIC_BASE_URL` to the deployed URL and attach the
  tool webhook in Bolna. For local development, expose the server with a tunnel
  (`cloudflared tunnel --url http://localhost:8000`).

The app is deployed on Render at
https://aangan-lap-voice-agent.onrender.com/dashboard.

See the README for the full quickstart.

---

## 10. Design decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Prompt-driven Bolna agent | Works without a public server; easy to import and test | Rules must be re-stated carefully in the prompt; no live deterministic guardrail |
| Deterministic Python engine | Exact, testable rules; offline replay | Not automatically authoritative during the live call unless tools are attached |
| Free browser WebRTC path | No DLT/telephony cost | Requires a mic; judges need a public link |
| Bolna-hosted recordings | Public MP3 URLs, no storage work | Recording availability depends on Bolna |
| No auto-hangup | Testing showed the completion-check hangup ended calls too early | The agent may add a short goodbye after a terminal line; silence/max-duration still close the call |
| SQLite dashboard | Zero setup, local-first | Not multi-user; fine for a demo |

The auto-hangup experiment is documented in `PROMPT_CHANGELOG.md`: it was added,
tested, and reverted because it caused premature endings. That history is kept
on purpose — it is evidence of testing, not a hidden failure.

---

## 11. Security and privacy

- `.env` is gitignored; no API keys are committed.
- The dashboard is unauthenticated and intended for local/demo use. Put it behind
  a tunnel only for the submission window.
- The agent never asks for Aadhaar, PAN, card numbers, OTPs, or bank passwords.
- Recordings and transcripts are the tester's own calls; review them before
  sharing publicly.

---

## 12. Known limitations

- The live agent is prompt-driven; the deterministic engine is used for replay
  and tests, not as a hard runtime guardrail unless the tool webhook is attached.
- No automatic hangup after a terminal line (deliberate, after the revert). The
  call ends on silence (10 s), max duration (300 s), or the customer hanging up.
- Transcript quality depends on Deepgram and the phone line; the prompt asks the
  agent to confirm critical mishears.
- SQLite and the dashboard are single-user.
- Only English and Hindi are supported.

---

## 13. Future work

- Attach the deterministic engine as a live Bolna tool for hard runtime guarantees.
- Add a post-call LLM extractor to fill slots when the transcript is ambiguous.
- Add authentication and multi-user support to the dashboard.
- Add more languages and a voice-A/B test.
- Add automated regression runs against recorded calls.
