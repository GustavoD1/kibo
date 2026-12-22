"""Tier 0 on the Neural Engine: Apple's on-device foundation model (FoundationModels, via tools/afm/afm).

Why: the weights are managed by macOS (Apple Intelligence), so using it costs Kibo ~20 MB instead of
loading Qwen (~5.5 GB) or Gemma (~14.5 GB). Used only for small, read-only jobs:
- classify a request's weight (routine/complex) when the keyword router is unsure;
- answer simple vault questions from retrieved excerpts (no tools, no writes);
- short recaps (nightly consolidation).
Anything it cannot do well falls back to the MLX profiles.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from . import lang
from .config import TOOLS_DIR

from .config import DATA_DIR  # noqa: E402

AFM = DATA_DIR / "bin" / "afm"  # built from SOURCE by `kibo setup`, and again after an update (refresh)
SOURCE = next((p for p in (d / "native" / "afm" / "afm.swift" for d in (Path(__file__).parent, Path(__file__).parent.parent))
               if p.exists()), None)  # inside the package when installed, next to it in the repository
NOT_FOUND = "NO_CONSTA"
MAX_CONTEXT_CHARS = 6000
STRONG_MATCH = 0.45  # top-note similarity needed before the small Apple model may answer on its own  # the system model has a ~4K-token window


def build() -> str:
    """Compile the helper. "" when it worked; else why not, and the one there was stays."""
    if sys.platform != "darwin" or not SOURCE or not shutil.which("swiftc"):
        return "necesita macOS en Apple Silicon y swiftc (xcode-select --install). Opcional."
    AFM.parent.mkdir(parents=True, exist_ok=True)
    new = AFM.with_name(f"afm.{os.getpid()}")
    r = subprocess.run(["swiftc", "-O", "-parse-as-library", str(SOURCE), "-o", str(new)], capture_output=True, text=True)
    if r.returncode == 0:
        os.replace(new, AFM)  # never half a helper, nor over one that is running
    AFM.with_name("afm.source").write_text(_source_id())  # after a failure too: not tried again at every start
    return "" if r.returncode == 0 else r.stderr[-200:] or f"swiftc: {r.returncode}"


def _source_id() -> str:
    return hashlib.sha256(SOURCE.read_bytes()).hexdigest()


def refresh() -> None:
    """After an update, build this version's helper (~1 s). Only if there was one: without the command line tools,
    calling swiftc opens a macOS dialog. 2026-12-22: who updated to 0.4.0 kept the helper that could not listen."""
    built = AFM.with_name("afm.source")
    with contextlib.suppress(OSError):
        if AFM.exists() and SOURCE and (built.read_text() if built.exists() else "") != _source_id():
            build()


@lru_cache(maxsize=1)
def available() -> bool:
    if not AFM.exists():
        return False
    try:
        out = subprocess.run([str(AFM), "--check"], capture_output=True, text=True, timeout=10).stdout
        return out.strip() == "available"
    except Exception:  # noqa: BLE001
        return False


def ask(text: str, instructions: str, timeout: float = 60) -> str:
    proc = subprocess.run([str(AFM), "--instructions", instructions], input=text, capture_output=True,
                          text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "afm failed")
    return proc.stdout.strip()


def is_complex(request: str) -> bool:
    """Analysis, plans, long writing. ~0.3 s; the planner it replaces also chose tools nobody used and took 1.2 s
    (2026-12-22). False when the Apple model is not available or refuses the topic."""
    if not available():
        return False
    try:
        return subprocess.run([str(AFM), "--weight"], input=request[:2000], capture_output=True, text=True,
                              timeout=10).stdout.strip() == "complex"
    except Exception:  # noqa: BLE001
        return False


WEB_INSTRUCTIONS = """Decide whether a question can only be answered well with up-to-date information from the \
internet. Answer WEB only when the answer depends on what is happening now or changed recently: news, recent events, \
the latest products, models or versions, releases, current prices, weather, sports results, who currently holds a \
job. Answer LOCAL for everything else: definitions, history, science, how-to, code, translations, recipes, ideas, \
advice, writing, questions about the user's own life, notes or projects, and short replies in the conversation \
(yes, no, thanks, ok, giving permission, go ahead).
Examples:
¿Qué es un agujero negro? -> LOCAL
¿Cuál es el último modelo de Google? -> WEB
Escríbeme un email para mi jefe -> LOCAL
What happened with Tesla this month? -> WEB
¿Qué tengo pendiente esta semana? -> LOCAL
¿Cuánto vale el oro? -> WEB
¿Quién dirige ahora Google? -> WEB
Tienes mi permiso -> LOCAL
Vale, hazlo -> LOCAL
Ok, go on -> LOCAL
Reply with one word: WEB or LOCAL."""


DOC_Q_INSTRUCTIONS = """The user attached a document (a summary of a book, a guide, a report) and asks a question. \
Decide whether the answer is inside the document or needs information from the internet that a document like that \
never has: ratings, reviews, scores, prices, sales, awards, what critics or readers say, news, the author's other \
works, anything recent. Answer DOC when the document can answer: what it is about, its main points, its chapters, \
what it says about something, its author or title, a summary, an opinion about its ideas. Answer WEB only for the other.
Examples:
Resúmeme este documento -> DOC
¿Qué dice del terrorismo? -> DOC
¿Cuánto cuesta este libro? -> WEB
What is this report about? -> DOC
¿Qué valoración tiene en Amazon? -> WEB
Reply with one word: DOC or WEB."""


def beyond_doc(question: str) -> bool:
    """A question about the attached document that only the internet answers («¿qué puntuación tiene este libro?»,
    2026-12-07). needs_web said WEB for «dime de qué trata este documento». 20/20, then 15/16 on new phrases
    (2026-12-07). False when the Apple model is not available: the answer says it is not in the document."""
    if not available():
        return False
    votes = []
    for _ in range(3):  # 2026-12-10: one call flipped between searching and offering to search; two of three decide
        try:
            out = ask(f"{question.strip()[:600]} ->", DOC_Q_INSTRUCTIONS, timeout=10).upper()
        except Exception:  # noqa: BLE001
            return False
        votes.append("WEB" in out and "DOC" not in out)
        if len(votes) == 2 and votes[0] == votes[1]:
            break
    return sum(votes) * 2 > len(votes)


def needs_web(question: str) -> bool:
    """Does answering need today's information? Understands the sentence instead of matching words. 61/61 on
    our Spanish/English test set (2026-12-03), ~0.3 s. False when the Apple model is not available.
    2026-12-05: short replies and «who holds X now» added (41/44 on a new set, was 38/44)."""
    if not available():
        return False
    try:
        out = ask(f"{question.strip()[:600]} ->", WEB_INSTRUCTIONS, timeout=10).upper()
    except Exception:  # noqa: BLE001
        return False
    return "WEB" in out and "LOCAL" not in out


DOC_WEB_INSTRUCTIONS = """Someone asks for a document (Word, PDF, Excel, slides). Decide whether writing it well needs \
up-to-date facts from the internet. Answer WEB when its topic depends on the present or recent changes: current \
politics or government, who holds a job now, news, recent events, the current state of a country, market, company, \
technology or sport, current prices, rates or laws, the latest products or versions. Answer LOCAL when it does not: \
blank documents, templates, letters, CVs, recipes, timeless explanations, history, science, how-to, exercises, the \
user's own notes, folder or projects.
Examples:
Créame un Word sobre la situación económica de Argentina -> WEB
Hazme un PDF con la receta de la paella -> LOCAL
Write a report on the latest AI models -> WEB
Créame un Word en blanco -> LOCAL
Reply with one word: WEB or LOCAL."""


def doc_needs_web(request: str) -> bool:
    """needs_web() reads «créame un Word sobre la política española» as writing → LOCAL (2026-12-05). This asks about
    the document's topic instead: 24/24 on a Spanish/English set. False without the Apple model."""
    if not available():
        return False
    try:
        out = ask(f"{request.strip()[:600]} ->", DOC_WEB_INSTRUCTIONS, timeout=10).upper()
    except Exception:  # noqa: BLE001
        return False
    return "WEB" in out and "LOCAL" not in out


def search_query(question: str, previous: str, answer: str = "") -> str | None:
    """A follow-up as a standalone web query: «¿y el del Madrid?» after «¿Quién es el entrenador del Barça?» →
    «entrenador del Madrid». The previous answer is given too: «esta vulnerabilidad» may name something only the
    answer said (2026-12-04). None when the Apple model is not available or answers something odd."""
    if not available():
        return None
    said = f"\nPrevious answer (start): {' '.join(answer.split())[:500]}" if answer else ""
    try:
        out = ask(f"Previous question: {previous.strip()[:400]}{said}\nLast message: {question.strip()[:400]}",
                  "Rewrite the user's last message as one short, standalone web search query, in the same language "
                  "as the message. Use the previous question and answer only to fill in what the last message leaves "
                  "out (who or what it is about, e.g. «this vulnerability» → the one the answer named). Keep names "
                  "exactly. Reply with the query only, no quotes.", timeout=10)
    except Exception:  # noqa: BLE001
        return None
    out = out.strip().strip('"«»').strip()
    return out if out and "\n" not in out and len(out) <= 160 else None


def answer_from_vault(question: str) -> tuple[str | None, list[str]]:
    """Read-only RAG answer. Returns (answer, files) or (None, files) when it should escalate."""
    if not available():
        return None, []
    sys.path.insert(0, str(TOOLS_DIR))
    import index
    index.build()
    from .agent import KNOWLEDGE
    hits = [h for h in index.query(question, limit=9) if h["score"] > 0.3 and h["file"].startswith(KNOWLEDGE)][:5]
    if not hits or hits[0]["score"] < STRONG_MATCH:  # only when the notes clearly cover the question
        return None, []
    ctx, used = "", []
    for h in hits:
        block = f"[{h['file'][:-3]}]\n{h['text']}\n\n"
        if len(ctx) + len(block) > MAX_CONTEXT_CHARS:
            break
        ctx += block
        used.append(h["file"])
    instructions = ("Eres Kibo, asistente del owner; háblale de tú (los datos del perfil son suyos: «tienes», "
                    "«te gusta»). Responde en " + lang.name_es() + " con tus palabras, en 1-4 frases (no "
                    "copies los extractos ni sus listas), usando SOLO la información de los extractos. "
                    "Cita cada dato con la ruta entre corchetes dobles tal cual aparece, por ejemplo "
                    "[[wiki/profile]]. Si los extractos no contienen la respuesta, responde exactamente "
                    f"{NOT_FOUND}. No inventes.")
    try:
        out = ask(f"Extractos del vault:\n{ctx}\nPregunta: {question}", instructions)
    except Exception:  # noqa: BLE001
        return None, used
    if not out or NOT_FOUND in out:
        return None, used
    cited = set(re.findall(r"\[\[([^\]|#]+)", out))
    if not cited:  # an answer without citations is not trusted
        return None, used
    from .agent import bad_links
    if bad_links(out):  # an invented citation means it is guessing: let the MLX model answer instead
        return None, used
    return out, used


def recap(facts: dict) -> list[str]:
    out = ask(json.dumps(facts, ensure_ascii=False)[:MAX_CONTEXT_CHARS],
              "Eres Kibo. Con los datos dados, escribe en español máximo 5 viñetas cortas: qué se hizo, qué "
              "falló y por qué, qué queda pendiente para el owner. No repitas totales ni fechas. Sin inventar, "
              "sin saludos, sin preguntas.")
    return [l.strip(" -*•") for l in out.splitlines() if l.strip(" -*•")][:5]


def answer_free(question: str, web_block: str = "", history: str = "") -> str:
    """The owner chose the Apple model: answer anything, with their notes (and web results) as context."""
    from .agent import with_notes
    ctx = (with_notes(question)[:3000] + ("\n\n" + web_block[:3000] if web_block else ""))
    if history:  # the on-device model has a small window: the latest turns only
        ctx = f"Conversación reciente:\n{history[-2000:]}\n\nAhora el owner dice: {ctx}"
    return ask(ctx[:MAX_CONTEXT_CHARS],
               "Eres Kibo, asistente del owner; háblale de tú. Responde en " + lang.name_es() + ", breve y natural, empezando por "
               "la respuesta. Si usas sus notas, cita con [[ruta]]; si no vienen al caso, responde con lo que sabes, "
               "sin avisos. Si hay resultados de internet, úsalos y cítalos con [n]. Nunca digas que no tienes internet.")
