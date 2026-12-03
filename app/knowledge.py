"""LAP knowledge base (RAG-lite) — feeds `additional_context_from_rag`.

Small, local, no vector DB. Same shape as the Saathi repo's `knowledge.py`: split
the markdown on `## key` headers and do keyword scoring. Swap `retrieve()` for a
real vector store later without changing callers.
"""
from __future__ import annotations

import re
from pathlib import Path

_KB_PATH = Path(__file__).resolve().parent.parent / "data" / "lap_knowledge.md"

_ALIASES = {
    "what is lap": "what-is-lap",
    "loan against property": "what-is-lap",
    "property type": "eligible-property",
    "agricultural": "eligible-property",
    "residential": "eligible-property",
    "commercial": "eligible-property",
    "industrial": "eligible-property",
    "ownership": "ownership",
    "joint": "ownership",
    "sole": "ownership",
    "document": "documents",
    "originals": "documents",
    "amount": "loan-amount",
    "how much": "loan-amount",
    "income": "income",
    "cash": "income",
    "bank": "income",
    "salaried": "income",
    "self employed": "income",
    "market value": "market-value",
    "valuation": "market-value",
    "tenure": "tenure",
    "years": "tenure",
    "transfer": "transfer",
    "emi": "transfer",
    "balance transfer": "transfer",
    "interest": "rates",
    "rate": "rates",
    "processing fee": "rates",
    "next": "next-steps",
}

_chunks: dict[str, str] | None = None


def _load() -> dict[str, str]:
    global _chunks
    if _chunks is not None:
        return _chunks
    text = _KB_PATH.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    cur: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^##\s+([a-z0-9:_-]+)\s*$", line.strip())
        if m:
            if cur:
                out[cur] = "\n".join(buf).strip()
            cur = m.group(1)
            buf = []
        elif cur:
            buf.append(line)
    if cur:
        out[cur] = "\n".join(buf).strip()
    _chunks = out
    return out


def retrieve(query: str) -> dict | None:
    chunks = _load()
    q = (query or "").lower().strip()
    if not q:
        return None
    if q in chunks:
        return {"key": q, "content": chunks[q]}
    best = None
    for phrase, key in _ALIASES.items():
        if phrase in q and key in chunks and (best is None or len(phrase) > len(best[0])):
            best = (phrase, key)
    if best:
        return {"key": best[1], "content": chunks[best[1]]}
    q_tokens = set(re.findall(r"[a-z]+", q))
    scored = []
    for key, body in chunks.items():
        body_tokens = set(re.findall(r"[a-z]+", (key + " " + body).lower()))
        score = len(q_tokens & body_tokens)
        if score:
            scored.append((score, key))
    if scored:
        scored.sort(reverse=True)
        key = scored[0][1]
        return {"key": key, "content": chunks[key]}
    return None


def context_block() -> str:
    """The full product knowledge, formatted for the prompt's RAG slot."""
    lines = []
    for key, body in _load().items():
        lines.append(f"- {key}: {body.strip()}")
    return "\n".join(lines)


def topics() -> list[str]:
    return sorted(_load().keys())
