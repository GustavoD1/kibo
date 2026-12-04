"""Which language Kibo answers in: the owner's default (kibo.toml `language`) unless the message is clearly in
another supported language. Set once per request in handle(); prompts read it.

Detection is a cheap stop-word count (no model): short or mixed messages keep the default, so a Spanish
sentence with a few English terms («revisa el workflow de GitHub») is still Spanish.
"""

from __future__ import annotations

import re

from .config import LANGUAGE

STOP = {
    "en": {"the", "and", "is", "are", "you", "your", "with", "for", "this", "that", "of", "to", "in", "it", "what",
           "how", "can", "do", "does", "my", "me", "i", "a", "an", "please", "about", "give", "tell", "why",
           "which", "where", "when", "should", "would", "could", "have", "has", "be", "on", "from", "write"},
    "es": {"el", "la", "los", "las", "que", "de", "y", "es", "en", "un", "una", "para", "con", "por", "tu", "te",
           "mi", "me", "qué", "cómo", "dónde", "cuándo", "por qué", "lo", "se", "del", "al", "sobre", "dame",
           "dime", "hazme", "puedes", "quiero", "esto", "eso", "como", "pero", "más", "muy", "no", "si", "sí"},
}
NAMES_ES = {"es": "español", "en": "inglés"}     # for Spanish prompts: «Responde en inglés»
NAMES_EN = {"es": "Spanish", "en": "English"}    # for English briefings

current = LANGUAGE if LANGUAGE in STOP else "es"


def detect(text: str) -> str | None:
    """'en' / 'es' when the message clearly is in that language, else None (keep the default)."""
    words = re.findall(r"[a-záéíóúñü']+", text.lower())
    if len(words) < 3:
        return None
    score = {k: sum(w in s for w in words) for k, s in STOP.items()}
    score["es"] += 2 * len(re.findall(r"[áéíóúñ¿¡]", text.lower()))
    best = max(score, key=score.get)
    others = max(v for k, v in score.items() if k != best)
    return best if score[best] >= 2 and score[best] >= 2 * max(others, 1) else None


def set_for(text: str) -> str:
    global current
    current = detect(text) or (LANGUAGE if LANGUAGE in STOP else "es")
    return current


def name_es() -> str:
    return NAMES_ES.get(current, "español")


def name_en() -> str:
    return NAMES_EN.get(current, "Spanish")


def hint(always: bool = False) -> str:
    """Appended to the user's message when it is not in the default language (small models need the nudge).
    always: say it in the default language too (Kibo Core: after English turns Gemma kept answering in English)."""
    if current != LANGUAGE:
        return f"\n\n(Answer in {name_en()}: the owner wrote in {name_en()}.)"
    return f"\n\n(Responde en {name_es()}.)" if always else ""
