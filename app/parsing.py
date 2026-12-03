"""Normalizers + parsers for messy, real-world customer language.

The agent never "hears" the customer — it reads a speech-to-text transcript,
often wrong. These helpers turn those messy strings into canonical slot values
and are intentionally forgiving, but they NEVER decide eligibility on their own:
`eligibility.py` does that, and it can ask for confirmation first.

Nothing here calls a model. It is deterministic and unit-tested.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Property type
# ---------------------------------------------------------------------------
def normalize_property_type(text: str) -> str | None:
    t = (text or "").lower()
    if re.search(r"agri|kheti|khet|farm|krishi|खेती|खेत", t):
        return "agricultural"
    if re.search(r"industri|factory|plant\b|manufactur", t):
        return "industrial"
    if re.search(r"commerc|shop|office|dukan|showroom|warehouse|godown|show room", t):
        return "commercial"
    if re.search(r"residen|house|flat|apartment|home\b(?!\s*loan)|ghar|makan|villa|bungalow", t):
        return "residential"
    if re.search(r"\bplot\b|\bland\b|vacant|zameen|जमीन", t):
        return "other"  # ambiguous -> clarify, not disqualify
    return None


# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------
def normalize_ownership(text: str) -> str | None:
    t = (text or "").lower()
    if re.search(r"not (in )?my name|father'?s name|papa ke naam|mother'?s name|"
                 r"someone else|rented|kiraye|not mine|in my father|family property but", t):
        return "non_owner"
    if re.search(r"joint|with (my )?(wife|husband|brother|sister|father|mother|family|partner)|"
                 r"co[- ]?owner|sanyukt|dono ke naam|both of us|both (our )?names|"
                 r"(wife|husband|brother|sister)'?s name|my name and|and my name", t):
        return "joint"
    if re.search(r"sole|only me|my own|individually|single owner|mera naam|apne naam|"
                 r"my name|khud ke naam", t):
        return "sole"
    return None


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def normalize_documents(text: str) -> str | None:
    t = (text or "").lower()
    if re.search(r"with (the |another |other )?bank|pledged|mortgaged with|bank ke paas|"
                 r"hypothecat|given to bank|bank mein rakh", t):
        return "pledged_with_bank"
    # negatives checked before positives ("no originals" must not read as ready)
    if re.search(r"photocopy|xerox|not available|"
                 r"(don'?t|do not) have (the |any |my |all )*(original )?(papers|documents|originals)|"
                 r"nahi hai|registry pending|not ready|no papers|papers nahi|no originals|"
                 r"without (the )?(papers|documents)|not with me", t):
        return "not_available"
    if re.search(r"original|(papers?|documents?).{0,12}(ready|available)|"
                 r"have\b.{0,15}(papers|documents|originals)|"
                 r"ready hai|papers hai|documents hai", t):
        return "originals_ready"
    return None


# ---------------------------------------------------------------------------
# Occupation
# ---------------------------------------------------------------------------
def normalize_occupation(text: str) -> str | None:
    t = (text or "").lower()
    if re.search(r"self[- ]?employ|business|own (shop|business)|dukan|freelanc|"
                 r"contractor|professional|consultant|trader|shop owner|apna kaam|khud ka", t):
        return "self_employed"
    if re.search(r"salari|job\b|employed|service|naukri|salary|private job|govt job|employee", t):
        return "salaried"
    if re.search(r"retired|pensioner|student|farmer|kisan|housewife|homemaker|"
                 r"unemployed|no income|dependent", t):
        return "other"
    return None


# ---------------------------------------------------------------------------
# Income mode
# ---------------------------------------------------------------------------
def normalize_income_mode(text: str) -> str | None:
    t = (text or "").lower()
    if re.search(r"\bboth\b|mixed|kuch cash kuch|partly|some cash some|"
                 r"thoda cash thoda", t):
        return "mixed"
    has_bank = re.search(r"bank|account|salary account|neft|imps|cheque|check\b|online|upi|transfer", t)
    has_cash = re.search(r"cash|nakad|nagad|haath|hand|नकद", t)
    no_bank = re.search(r"no bank|not (have|use) (a |any )?bank|bank account nahi|bank nahi|"
                        r"without (a )?bank", t)
    if has_cash and (no_bank or not has_bank):
        return "cash"
    if has_bank and not has_cash:
        return "bank"
    if has_cash and has_bank:
        return "mixed"
    return None


# ---------------------------------------------------------------------------
# Amounts (returns rupees as int) and tenure (years as int)
# ---------------------------------------------------------------------------
_SMALL = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_UNITS_1_9 = {k: v for k, v in _SMALL.items() if v <= 9}


def _number_words_to_digits(text: str) -> str:
    """Turn spoken English numbers into digits so 'sixty lakh' -> '60 lakh'."""
    t = (text or "").lower()

    def combo(m):
        return str(_TENS[m.group(1)] + _UNITS_1_9[m.group(2)])

    t = re.sub(r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[\s-]"
               r"(one|two|three|four|five|six|seven|eight|nine)\b", combo, t)

    def single(m):
        w = m.group(0)
        if w in _SMALL:
            return str(_SMALL[w])
        if w in _TENS:
            return str(_TENS[w])
        if w == "hundred":
            return "100"
        return w

    t = re.sub(r"\b(" + "|".join(list(_SMALL) + list(_TENS) + ["hundred"]) + r")\b", single, t)
    return t


def has_year_cue(text: str) -> bool:
    return bool(re.search(r"year|years|yrs?\b|saal|sal\b|वर्ष|साल", (text or "").lower()))


def has_amount_cue(text: str) -> bool:
    return bool(re.search(r"lakh|lakhs|lac|lacs|crore|cr\b|rupee|rupaye|amount|borrow|"
                          r"need|want|करोड़|लाख", (text or "").lower()))


_MULT = {
    "crore": 10_000_000, "cr": 10_000_000,
    "lakhs": 100_000, "lakh": 100_000, "lacs": 100_000, "lac": 100_000, "l": 100_000,
    "thousand": 1_000, "k": 1_000,
}


def parse_amount(text: str) -> int | None:
    t = _number_words_to_digits(text).replace(",", "").replace("₹", "")
    # Prefer a number that is explicitly followed by a unit ("60 lakh", "1 cr",
    # "50L", "50k") so a tenure number earlier in the sentence isn't mistaken for it.
    m = re.search(r"(\d+(?:\.\d+)?)\s*(crore|cr|lakhs|lakh|lacs|lac|thousand|l|k)\b", t)
    if m:
        val = float(m.group(1)) * _MULT[m.group(2)]
        return int(round(val)) if val > 0 else None
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    if not m:
        return None
    num = float(m.group(1))
    if num >= 100_000:
        val = num                     # already rupees, e.g. 7500000
    elif num < 1_000:
        val = num * 100_000           # bare small number -> lakhs (Indian LAP context)
    else:
        val = num                     # 1000..99999 -> rupees
    return int(round(val)) if val > 0 else None


_YEAR_WORD = r"(?:years?|yrs?|saal|साल|वर्ष|\bsal\b)"
_NUM = r"(\d+(?:\.\d+)?)"


def parse_tenure(text: str) -> int | None:
    t = _number_words_to_digits(text or "")
    # Number right before the year word ("10 years", "3 saal"), else right after
    # ("years: 10"), else fall back to the last number (tenure is usually stated last).
    m = re.search(_NUM + r"\s*[- ]?\s*" + _YEAR_WORD, t)
    num = float(m.group(1)) if m else None
    if num is None:
        m = re.search(_YEAR_WORD + r"\s*[- :]*\s*" + _NUM, t)
        if m:
            num = float(m.group(1))
    if num is None:
        nums = re.findall(_NUM, t)
        if not nums:
            return None
        num = float(nums[-1])
    return int(round(num)) if num > 0 else None


# ---------------------------------------------------------------------------
# Transfer detection (existing loan / EMI reduction / balance transfer)
# ---------------------------------------------------------------------------
_CLOSED = re.compile(
    r"closed|already (paid|repaid)|loan (is )?(over|done|finished|clear)|"
    r"band ho gaya|chuka|no (existing |pending )?loan|koi loan nahi", re.I)

# Explicit transfer intent always wins (even if phrased with a negation elsewhere).
_TRANSFER_INTENT = re.compile(
    r"reduce (my |the )?emi|lower (the )?emi|emi kam|balance transfer|\bbt\b|"
    r"refinanc|top[- ]?up|another loan|loan chal raha|purana loan|"
    r"transfer (my |the )?loan", re.I)

# Negated loan/mortgage mention must NOT be read as an existing loan.
_NEG_LOAN = re.compile(
    r"\b(no|not|don'?t|do not|doesn'?t|didn'?t|never|nahi|nahin)\b"
    r"[^.!?]{0,18}?\b(home|existing|pending|active|any|a|an|the)?\s*"
    r"(loan|mortgage|emi)\b", re.I)

_TRANSFER_MENTION = re.compile(
    r"already (have|taken)|existing loan|loan on (the |my )?property|home ?loan|"
    r"mortgage|property (is )?(already )?(pledged|mortgaged)", re.I)


def detect_transfer(text: str) -> bool:
    t = text or ""
    if _TRANSFER_INTENT.search(t):
        return True
    if _CLOSED.search(t) or _NEG_LOAN.search(t):
        return False
    return bool(_TRANSFER_MENTION.search(t))


def normalize_market_value(text: str) -> int | str | None:
    t = (text or "").lower()
    if re.search(r"no idea|don'?t know|not sure|pata nahi|unknown|koi andaza nahi", t):
        return "unknown"
    return parse_amount(t)


# ---------------------------------------------------------------------------
# Structured extraction.
#
# `extract_enums` pulls out only the unambiguous categorical answers. Numbers
# are deliberately NOT parsed here: in free speech "ten years" and "ten lakh"
# look identical to a naive regex, so the state machine decides numeric fields
# from context (what it just asked) in tools.respond().
# ---------------------------------------------------------------------------
def extract_enums(text: str) -> dict:
    fields: dict = {}
    if (v := normalize_property_type(text)) is not None:
        fields["property_type"] = v
    if (v := normalize_ownership(text)) is not None:
        fields["ownership"] = v
    if (v := normalize_documents(text)) is not None:
        fields["documents"] = v
    if (v := normalize_occupation(text)) is not None:
        fields["occupation"] = v
    if (v := normalize_income_mode(text)) is not None:
        fields["income_mode"] = v

    flags: dict = {}
    if detect_transfer(text):
        flags["existing_loan"] = True
    return {"fields": fields, "flags": flags}


def extract(text: str) -> dict:
    """Legacy/best-effort full extraction. Kept for ad-hoc scripts/tests.

    Prefer `extract_enums` + context-aware numeric handling in the call engine.
    """
    out = extract_enums(text)
    fields = dict(out["fields"])
    if (v := parse_amount(text)) is not None:
        fields.setdefault("loan_amount", v)
    if (v := parse_tenure(text)) is not None:
        fields.setdefault("tenure", v)
    out["fields"] = fields
    return out
