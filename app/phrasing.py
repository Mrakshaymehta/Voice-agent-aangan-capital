"""Turn a decision into the agent's next spoken line (English + Hindi).

Shared by the CLI simulator and the browser Studio so both say the same thing.
The phone agent phrases naturally from the system prompt; these strings are the
deterministic fallback/demo text.
"""
from __future__ import annotations

from .eligibility import QUESTIONS
from .tools import Session

HINDI_ASKS = {
    "property_type": "जी, प्रॉपर्टी किस तरह की है? रेसिडेंशियल, कमर्शियल, इंडस्ट्रियल या एग्रीकल्चरल?",
    "ownership": "प्रॉपर्टी आपके नाम पर है या संयुक्त रूप से किसी और के साथ?",
    "documents": "क्या प्रॉपर्टी के ओरिजिनल दस्तावेज़ वेरिफिकेशन के लिए तैयार हैं?",
    "loan_amount": "आप कितना लोन लेना चाहते हैं?",
    "occupation": "आप सैलरीड हैं या सेल्फ-एम्प्लॉयड?",
    "income_mode": "आपकी आमदनी बैंक अकाउंट में आती है या कैश में?",
    "market_value": "प्रॉपर्टी की अनुमानित मौजूदा मार्केट वैल्यू क्या है?",
    "tenure": "आप कितने सालों की अवधि में लोन चुकाना चाहेंगे?",
}
HINDI_MSG = {
    "DISQ_PROPERTY": "इस ऑफर के लिए सिर्फ रेसिडेंशियल, कमर्शियल या इंडस्ट्रियल प्रॉपर्टी मान्य है। एग्रीकल्चरल प्रॉपर्टी नहीं हो सकती।",
    "DISQ_INCOME": "इस ऑफर के लिए आमदनी बैंक अकाउंट में आनी चाहिए। सिर्फ कैश आमदनी मान्य नहीं है।",
    "DISQ_DOCS": "ओरिजिनल दस्तावेज़ ज़रूरी हैं। इनके बिना अभी आगे नहीं बढ़ सकते।",
    "DISQ_OWNERSHIP": "प्रॉपर्टी आपके नाम पर होनी चाहिए, अकेले या संयुक्त रूप से।",
    "TRANSFER": "चूँकि प्रॉपर्टी पर पहले से लोन है या आप EMI कम करना चाहते हैं, हमारे लोन-ट्रांसफर स्पेशलिस्ट जल्द आपसे संपर्क करेंगे।",
    "OFFER_CAP": "इस ऑफर में अधिकतम पचहत्तर लाख तक मिल सकते हैं। क्या यह रकम आपके लिए ठीक है?",
    "OFFER_TENURE_MIN": "कम से कम तीन साल की अवधि हो सकती है। क्या तीन साल ठीक रहेंगे?",
    "OFFER_TENURE_MAX": "अधिकतम पंद्रह साल की अवधि हो सकती है। क्या पंद्रह साल ठीक रहेंगे?",
    "CLARIFY_INCOME": "क्या आप बता सकते हैं कि आमदनी बैंक में आती है या कैश में?",
    "QUALIFIED": "आप इस ऑफर की शर्तें पूरी करते हैं। हमारे सीनियर लोन एक्सपर्ट जल्द ही सटीक ब्याज दर के साथ आपको कॉल करेंगे।",
}

_TERMINAL = {"qualified", "disqualified", "transfer", "closed"}


def is_hindi(language: str) -> bool:
    return str(language or "").lower().startswith("hi")


def opening(name: str, language: str) -> str:
    if is_hindi(language):
        return (f"नमस्ते, क्या मैं {name} जी से बात कर रही हूँ? मैं Aangan Capital से Aarohi "
                "बोल रही हूँ। क्या अभी दो मिनट बात कर सकती हूँ?")
    return (f"Hello, am I speaking with {name}? I'm Aarohi from Aangan Capital. Is this a "
            "good time for a quick two-minute call about a pre-approved offer?")


def speak(session: Session, language: str) -> str:
    d = session.last
    if d is None:
        return opening(session.customer_name, language)
    hi = is_hindi(language)
    if d.status in _TERMINAL or d.status in ("negotiation", "needs_confirmation", "needs_clarification"):
        return HINDI_MSG.get(d.reason_code, d.message or "") if hi else (d.message or "")
    nxt = d.next_slot
    if hi:
        return HINDI_ASKS.get(nxt, d.message or "")
    return QUESTIONS.get(nxt, "Could you tell me a little more?")
