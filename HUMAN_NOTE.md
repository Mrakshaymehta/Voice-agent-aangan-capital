# Human Note — Aangan Capital LAP Voice Agent

I built this as a prompt-first voice agent on Bolna, with Sarvam for the
Hindi/English voice and Deepgram for speech-to-text. The agent runs the
seven-point LAP check and follows the assignment rules: transfer first, confirm
before disqualifying, offer the ₹75L cap and the 3–15 year tenure boundary
instead of rejecting, and hand off only after all seven points are answered.

The main design choice was to keep the rules in a deterministic Python engine and
let the LLM handle the conversation. I used the engine as a test harness: 51 unit
tests and 31 scenarios run without a phone or API key, and the dashboard replays a
real transcript through the same engine after the call to show the slots and
decision. The live Bolna agent is prompt-driven, so it does not depend on a
public webhook, but I can attach the engine as a tool when I want hard runtime
checks.

Situations I planned for: agricultural property, property not in the customer's
name, photocopies only, cash income, mixed cash/bank income, amount above ₹75L
(accept the cap or decline), tenure outside 3–15, existing loan versus a closed
loan, documents pledged with another lender, wrong person, busy/callback, not
interested, silence, and garbled STT. The prompt asks the agent to confirm a
critical mishear before disqualifying and never to re-ask a point the customer
already answered.

What changed after testing:

- The first version merged occupation and income into one question. I split them
  into two separate questions and added a handoff gate so the agent cannot hand
  off with occupation unknown.
- I changed the opening to confirm the person before mentioning the loan offer,
  so a relative or wrong number does not hear financial details.
- I tried adding ready-made closing lines and an automatic hangup after a
  terminal line. On a real call the agent jumped to the handoff line after only
  the property type, and the completion check disconnected. I removed that
  change and went back to the previous behavior: the agent finishes the
  checklist and the call ends on silence, max duration, or the customer hanging
  up. That regression is documented in `PROMPT_CHANGELOG.md`.

STT was the biggest surprise. In one call "residential" came through as "thirty
inch", "sixty lakh" as "sixty legs", and "salaried" as "salil". The agent asked
short clarification questions instead of rejecting, which is the behavior I
wanted.

Known limitations: the live agent is prompt-driven, so the deterministic engine
is a test/replay layer rather than a hard runtime guardrail; there is no
automatic hangup after a terminal line; and the dashboard is single-user SQLite.
With more time I would attach the engine as a live tool, move to a stronger
instruction-following model if early handoffs recur, and add an automated
regression run over recorded calls.

I tested with real English and Hindi calls plus the offline suite. The recordings
and transcripts in the submission are from those calls.
