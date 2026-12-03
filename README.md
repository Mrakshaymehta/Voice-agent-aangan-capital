# Aangan Capital — LAP Qualification Voice Agent

An AI voice agent that calls an existing Aangan Capital customer, runs a
**7-point Loan Against Property (LAP) eligibility check** in natural **English or
Hindi**, applies the business rules exactly, and hands qualified leads to a human
loan expert.

The hard part is not the happy path. It is rule-faithful behaviour under
imperfect speech-to-text, out-of-order answers, and tricky edge cases. This repo
therefore keeps the compliance logic in a **deterministic Python engine** and
uses the LLM for conversation. The same rules power the live Bolna agent, the
offline test harness, and the post-call dashboard replay.

- **System prompt:** [`prompts/system_prompt.md`](prompts/system_prompt.md)
- **Architecture note:** [`ARCHITECTURE.md`](ARCHITECTURE.md)
- **Prompt changelog:** [`PROMPT_CHANGELOG.md`](PROMPT_CHANGELOG.md)
- **Human note:** [`HUMAN_NOTE.md`](HUMAN_NOTE.md)

---

## Contents

- [What it does](#what-it-does)
- [The 7 points and rules](#the-7-points-and-rules)
- [Repository architecture](#repository-architecture)
- [Quickstart](#quickstart)
- [Live voice setup (Bolna + Sarvam)](#live-voice-setup-bolna--sarvam)
- [Making it public](#making-it-public)
- [Call operations dashboard](#call-operations-dashboard)
- [Configuration](#configuration)
- [HTTP API](#http-api)
- [Testing](#testing)
- [Deliverables](#deliverables)
- [Known limitations](#known-limitations)
- [Security](#security)

---

## What it does

1. Opens with an identity check: confirms it is speaking with the right person
   before revealing any loan details.
2. Pitches the pre-approved LAP offer of up to ₹75,00,000.
3. Collects seven data points, one short question at a time.
4. Applies the decision logic:
   - transfer to a loan-transfer specialist when an existing loan/mortgage,
     EMI reduction, balance transfer, or top-up is mentioned;
   - disqualify only on a confirmed ineligible answer;
   - offer the ₹75L cap or the 3y/15y tenure boundary instead of rejecting;
   - hand off only when all seven points are answered and pass.
5. Handles messy STT by confirming critical mishears instead of rejecting.
6. Records the call, transcript, slots, and decision in the dashboard.

The live Bolna agent is **prompt-driven** (no public webhook required). The
deterministic engine is the reference implementation, the test oracle, and the
post-call replay engine behind the dashboard. It can also be attached as a live
tool webhook if you want hard runtime guarantees.

---

## The 7 points and rules

| # | Point | Eligible | Not eligible |
|---|---|---|---|
| 1 | Property type | Residential, Commercial, Industrial | Agricultural / not R-C-I |
| 2 | Ownership | Sole or joint (customer is an owner/co-owner) | Property not in the customer's name |
| 3 | Documents | Original documents ready | Photocopies only / not available now |
| 4 | Loan amount | ≤ ₹75,00,000 | > ₹75L → offer the cap |
| 5 | Occupation + income mode | Salaried or self-employed **and** bank income | Neither, or cash income |
| 6 | Market value | No rule — record it | — |
| 7 | Tenure | 3–15 years inclusive | Outside → offer the boundary |

**Decision order:** `transfer` → `disqualified` → `needs_confirmation` →
`needs_clarification` → `negotiation` (cap/tenure) → `qualified` → keep asking.

Key behaviours:

- **Transfer first.** Existing loan/mortgage on the property, balance transfer,
  EMI reduction, top-up, or documents pledged with a bank → warm transfer. A
  **closed** loan does not trigger it.
- **Confirm before disqualifying.** A disqualifying value from a garbled
  transcript gets one neutral confirmation question first.
- **Cap and boundary are offers, not rejections.** > ₹75L offers ₹75L; 2y/20y
  offers 3y/15y. Accept → continue; decline → polite close.
- **Handoff gate.** `qualified` only when all seven points are answered and pass.
- **Occupation and income are two questions.** A bank-income answer does not
  answer the occupation question.
- **Market value has no rule.** "No idea" is accepted and the call continues.

---

## Repository architecture

```
.
├── app/
│   ├── main.py            FastAPI app: dashboard, Studio, webhooks, calls, TTS/STT
│   ├── bolna.py           Bolna client: web-call session, phone calls, call fetch
│   ├── config.py          .env loading and feature flags
│   ├── db.py              SQLite helpers (customers, calls, turns)
│   ├── seed.py            optional demo calls (SEED_DEMO=1)
│   ├── slots.py           7-point state machine (out-of-order safe)
│   ├── eligibility.py     deterministic rules, decision order, next question
│   ├── parsing.py         forgiving normalizers (STT, amounts, tenure, etc.)
│   ├── tools.py           Session driver + tool dispatch
│   ├── phrasing.py        decision → spoken line (English + Hindi)
│   ├── knowledge.py       grounded LAP answers from data/lap_knowledge.md
│   ├── prompts.py         loads prompts/system_prompt.md + fills variables
│   ├── scenarios.py       canned conversations for tests
│   ├── sarvam.py          Sarvam TTS/STT for the browser Studio
│   ├── dashboard.html     call-operations UI
│   └── studio.html        clickable text demo with live slot panel
├── prompts/
│   └── system_prompt.md   the main prompt deliverable
├── data/
│   └── lap_knowledge.md   product facts (rates, fees, LTV, process)
├── db/
│   └── schema.sql         customers / calls / turns schema
├── scripts/
│   ├── check_services.py  verify Sarvam + Bolna keys
│   ├── create_bolna_agent.py  create Hindi/English Bolna agents
│   ├── make_call.py       place an outbound Bolna call
│   └── seed_demo.py       load demo calls for screenshots
├── tests/
│   ├── test_parsing.py
│   ├── test_handoff.py
│   └── test_scenarios.py
├── scenario_runner.py     runs all 31 scenarios
├── cli_call.py            terminal call simulator (no API key needed)
├── build_config.py        regenerates bolna_agent_config*.json
├── bolna_agent_config.json     Bolna config — Hindi
├── bolna_agent_config_en.json  Bolna config — English
├── ARCHITECTURE.md
├── PROMPT_CHANGELOG.md
├── HUMAN_NOTE.md
├── requirements.txt
├── setup.sh
└── start.sh
```

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full component diagram, call
lifecycle, data model, and design trade-offs.

---

## Quickstart

### Prerequisites

- Python 3.10+
- `pip`
- Optional for live calls: Sarvam and Bolna API keys

### 1. Install

```bash
git clone https://github.com/Mrakshaymehta/Voice-agent-aangan-capital.git
cd Voice-agent-aangan-capital
./setup.sh
# or: python3 -m pip install -r requirements.txt
```

### 2. Configure (only needed for live voice)

```bash
cp .env.example .env
# edit .env and set SARVAM_API_KEY and BOLNA_API_KEY
```

The offline engine, CLI, tests, and scenario runner work **without any keys**.

### 3. Run offline checks

```bash
python -m pytest -q          # 51 unit tests
python scenario_runner.py    # 31/31 scenario matrix
python cli_call.py           # chat with the engine in your terminal
python cli_call.py --language hi --script happy
```

### 4. Run the web app

```bash
./start.sh
# or: uvicorn app.main:app --reload --port 8000
```

- Studio: <http://localhost:8000/>
- Dashboard: <http://localhost:8000/dashboard>

The dashboard starts empty (`SEED_DEMO=0`) so your real test calls are the only
records.

---

## Live voice setup (Bolna + Sarvam)

The agent uses Bolna for orchestration, Deepgram for STT, OpenAI for the LLM, and
Sarvam for TTS. No Vobiz/DLT purchase is required for the demo path.

| Layer | Default |
|---|---|
| Orchestration | Bolna v2 agent API |
| STT | Deepgram `nova-3` (`multi-hi` for Hindi, `en` for English) |
| LLM | OpenAI `gpt-4o-mini` (configurable) |
| TTS | Sarvam `bulbul:v3`, voice `priya`, `hi-IN` / `en-IN` |
| Telephony | Bolna-hosted (Plivo); browser WebRTC for the free path |

### 1. Verify keys

```bash
python scripts/check_services.py --tts
```

### 2. Create the agents

```bash
python scripts/create_bolna_agent.py --language Hindi
python scripts/create_bolna_agent.py --language English
```

The script creates the agents and writes `BOLNA_AGENT_ID_HI` /
`BOLNA_AGENT_ID_EN` to `.env`. It uses the current
`prompts/system_prompt.md` and the voice stack above.

### 3. Free browser call (zero telephony cost)

1. Start the server.
2. Open <http://localhost:8000/dashboard>.
3. Click **+ New call → Browser call (free)**.

The server mints a short-lived Bolna Web Call session (the API key never reaches
the browser) and connects your mic over WebRTC. Each call is saved to the
dashboard.

### 4. Real phone call

```bash
python scripts/make_call.py --to +919876543210 --language Hindi --name Rahul
```

Or use **📞 Phone call** from the dashboard. This spends Bolna wallet credits.

### 5. Public link for judges

Expose the local dashboard with a tunnel:

```bash
cloudflared tunnel --url http://localhost:8000
# or: ngrok http 8000
```

Use the public `/dashboard` URL as the live web-call link. For live tool
webhooks, set `PUBLIC_BASE_URL` to the tunnel URL.

### 6. Recordings and transcripts

Bolna hosts the call recording at `telephony_data.recording_url` (public MP3).
The dashboard's **Refresh from Bolna** pulls the transcript, recording URL,
duration, and cost, then replays the transcript through the engine to rebuild the
7-point panel and decision.

---

## Making it public

The app is a long-running FastAPI service with a local SQLite call log. That
shape matters when choosing a host.

| Option | Works? | Notes |
|---|---|---|
| **Cloudflare Tunnel / ngrok** | **Yes — fastest** | `cloudflared tunnel --url http://localhost:8000` exposes the local dashboard while your machine runs. Best for the submission window. |
| **Render / Fly.io / Railway** | **Yes — recommended for a persistent deploy** | Python web service; attach a persistent disk for SQLite (or switch to Postgres). |
| **Vercel** | Possible, not recommended as-is | Vercel runs Python as serverless functions. The WebRTC browser call can work because the mic connects directly to Bolna, but SQLite writes are ephemeral and the call log will not persist across invocations. You would need an external DB (Turso/Postgres) and a `vercel.json` entrypoint. |
| **GitHub Pages** | No | Static hosting only; cannot run FastAPI or mint Bolna sessions. |

For the assignment, the simplest reliable public link is a **Cloudflare Tunnel**
to `/dashboard`. If you want a permanent URL, deploy to Render/Fly/Railway with a
persistent disk and set `PUBLIC_BASE_URL` to the deployed URL.

---

## Call operations dashboard

`/dashboard` is the submission-facing view:

- **KPIs:** total calls, qualified, disqualified, transfer, closed, average
  duration, recordings.
- **Call log:** search by name/phone/reason, filter by status, outcome, language,
  channel.
- **Call detail:** customer, phone, language, the **7-point eligibility panel**,
  the **decision**, the **full transcript**, the **recording player**, and call
  metadata.
- **Start calls:** browser call, phone call, or open the Studio.
- **Refresh from Bolna:** pull the latest transcript/recording for a call.
- **End call** and **attach provider id** actions.

Data lives in SQLite (`data/aangan.db`, gitignored). To load six demo calls for a
screenshot:

```bash
python scripts/seed_demo.py
```

---

## Configuration

Copy `.env.example` to `.env`. The important variables:

| Variable | Required | Purpose |
|---|---|---|
| `SARVAM_API_KEY` | For live TTS/STT | Sarvam `bulbul:v3` TTS and browser STT |
| `BOLNA_API_KEY` | For live calls | Bolna agent/call API |
| `BOLNA_AGENT_ID_HI` | For Hindi calls | Hindi agent id (written by the create script) |
| `BOLNA_AGENT_ID_EN` | For English calls | English agent id |
| `BOLNA_AGENT_ID` | Optional | Fallback agent id |
| `BOLNA_PARENT_AGENT_ID` | Optional | Parent agent id, if used |
| `BOLNA_LLM_PROVIDER` | Optional | Default `openai` |
| `BOLNA_LLM_MODEL` | Optional | Default `gpt-4o-mini` |
| `PUBLIC_BASE_URL` | For live tools | Public tunnel URL for Bolna webhooks |
| `DB_PATH` | Optional | SQLite path (default `data/aangan.db`) |
| `SEED_DEMO` | Optional | `1` loads demo calls; default `0` |
| `VOBIZ_AUTH_ID`, `VOBIZ_AUTH_TOKEN`, `VOBIZ_CALLER_ID` | Optional | Unused in the default path |

---

## HTTP API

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

## Testing

```bash
python -m pytest -q
python scenario_runner.py
```

- **51 unit tests** cover parsing, the handoff gate, and the rule engine.
- **31 scenarios** cover happy paths, agricultural property, confirm-first,
  cash income, pledged documents, existing/closed loans, amount cap
  accept/decline, tenure boundaries, mixed income, out-of-order answers, and
  early exits.

The CLI, Studio, dashboard replay, and phone agent all use the same rules, so an
offline pass is meaningful evidence.

---

## Deliverables

| Deliverable | Location |
|---|---|
| System prompt (text) | [`prompts/system_prompt.md`](prompts/system_prompt.md) |
| Architecture note | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| Prompt changelog | [`PROMPT_CHANGELOG.md`](PROMPT_CHANGELOG.md) |
| Human note (one page) | [`HUMAN_NOTE.md`](HUMAN_NOTE.md) |
| Bolna agent configs | `bolna_agent_config.json`, `bolna_agent_config_en.json` |
| Dashboard evidence | `/dashboard` (public via a tunnel) |

For the submission form, add the public recording/transcript links for:

- English happy path
- Hindi call (mandatory)
- Disqualification example
- Transfer example
- Edge/STT example
- Public live agent / web-call link

---

## Known limitations

- The live Bolna agent is prompt-driven. The deterministic engine is used for
  tests and post-call replay; attach the tool webhook if you want hard runtime
  guarantees.
- No automatic hangup after a terminal line. This was tested and reverted because
  it ended calls too early (see `PROMPT_CHANGELOG.md`). Calls end on silence
  (10 s), max duration (300 s), or the customer hanging up.
- Transcript quality depends on Deepgram and the phone line.
- SQLite and the dashboard are single-user.
- English and Hindi only.

---

## Security

- `.env` is gitignored; no API keys are committed.
- The dashboard is unauthenticated and intended for local/demo use.
- The agent never asks for Aadhaar, PAN, card numbers, OTPs, or bank passwords.
- Review your own recordings and transcripts before sharing them publicly.

---

## License

Built as a hiring assignment for Aangan Capital. Use and adapt freely for the
submission.
