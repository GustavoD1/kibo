"""Deterministic router: picks the skill, the task weight and whether to delegate, before any model runs.

Rules are plain keyword checks (accent- and case-insensitive) so they are fast, cheap and predictable.
The owner can tune the word lists; the action log shows where routing went wrong.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


SKILLS = [  # (skill file, trigger words) — first match wins
    ("save-chat", ["guarda este chat", "guarda el chat", "guardar este chat", "guarda esta conversacion",
                   "guarda la conversacion", "guarda en memoria este chat", "save this chat", "save the chat"]),
    ("daily-close", ["cierra el dia", "cerrar el dia", "close the day", "cierre del dia"]),
    ("weekly-reflect", ["reflexiona", "reflect", "revision semanal", "repaso semanal"]),
    ("ingest-source", ["ingiere", "ingesta", "ingest", "procesa la fuente", "procesa el archivo", "procesa raw"]),
    ("research-topic", ["ejecuta la investigacion", "investigacion aprobada", "run the approved research"]),
    ("propose-research", ["investiga", "research"]),  # Kibo's own learning; «busca en internet X» is a web answer
    ("onboarding", ["conoceme", "onboarding"]),
    ("create-skill", ["crea una skill", "crear una skill", "hazme una skill", "quiero una skill", "nueva skill",
                      "create skill"]),
    ("preference", ["prefiero", "recuerda que", "a partir de ahora", "no vuelvas a", "siempre que me"]),
    ("write-note", ["apunta en el wiki", "añade al wiki", "anade al wiki", "guarda en el wiki", "crea una nota",
                    "apunta que", "anota que", "toma nota"]),
]
DEFAULT_SKILL = "query-vault"
# «Quiero que me crees una skill que…» missed the list (2026-12-07) and the model answered «He creado la skill» with
# nothing saved. Any «create» verb before «skill»; «un md para una skill» is a file, «¿crees que…?» an opinion.
CREATE_SKILL_RE = re.compile(r"\b(?:cr[eé][aeé]\w*(?!\s+que)|h[aá]z(?:me)?|gener[ae]\w*|make|create|build|write)\b"
                             r"[^.?!]{0,40}?\bskill\b", re.I)
FILE_WORDS = re.compile(r"\b(md|markdown|archivo|fichero|documento|word|pdf|txt)\b", re.I)

# Big code work → delegate to an external AI (needs the owner's yes in the terminal).
DELEGATE_WORDS = ["refactoriza", "refactor", "escribe tests", "escribe los tests", "implementa",
                  "programa un", "programa una", "depura", "debug", "arregla el bug", "multi-archivo",
                  "varios archivos", "todos los scripts", "migra el codigo"]
# Heavier thinking → foco profile if RAM allows.
COMPLEX_WORDS = ["analiza", "analisis", "compara", "comparativa", "disena", "diseno", "planifica",
                 "plan de", "estrategia", "por que", "razona", "evalua", "sintesis", "sintetiza",
                 "pros y contras", "ventajas y desventajas", "propon", "arquitectura", "investiga",
                 "explica en detalle", "resume todo", "reflexiona"]
# Skills that write several pages: the 9B model failed them in evals (2026-12-02), foco passed.
HEAVY_SKILLS = {"weekly-reflect", "research-topic", "create-skill", "ingest-source", "daily-close"}


SPLIT_RE = re.compile(r"\s*(?:,?\s*y\s+luego|,?\s*y\s+despu[eé]s|;\s*despu[eé]s|\.\s+(?:luego|despu[eé]s|"
                      r"a\s+continuaci[oó]n)|,?\s*y\s+a\s+continuaci[oó]n)\s*,?\s*", re.I)


def split_steps(request: str, max_steps: int = 3) -> list[str]:
    """'Busca X y luego compáralo con Y' → ['Busca X', 'compáralo con Y']. Predictable, no model needed."""
    parts = [p.strip(" .,;") for p in SPLIT_RE.split(request) if p and p.strip(" .,;")]
    if len(parts) < 2:
        return [request]
    return parts[: max_steps - 1] + [" y ".join(parts[max_steps - 1:])] if len(parts) > max_steps else parts


# Words that always mean «this needs today's information» (Spanish + English). Anything else is decided by
# understanding the sentence (npu.needs_web), so the list only has to catch the obvious cases fast.
CURRENT_RE = re.compile(
    r"\b(actualidad|actual(es|mente)?|hoy|hoy en d[ií]a|ahora mismo|[uú]ltim[oa]s?|[uú]ltimamente|"
    r"reciente(s|mente)?|novedad(es)?|noticias?|esta semana|este mes|este a[nñ]o|la semana pasada|el mes pasado|"
    r"estos d[ií]as|precio|cotizaci[oó]n|tiempo que hace|resultado del?|qui[eé]n gan[oó]|de moda|en cartelera|"
    r"today|nowadays|currently|right now|latest|newest|recent(ly)?|news|this (week|month|year)|"
    r"(last|past) (week|month|few days)|these days|price|stock|weather|who won|20(2[5-9]|3\d))\b", re.I)
# «busca en internet», «search the web», «look it up online»: the owner asked for the web.
EXPLICIT_WEB = re.compile(r"\b(internet|la web|en la red|online|on-line|google\w*|googl[eé]a\w*|the web|web search|"
                          r"navega\w*|browse)\b", re.I)
# A short reply to the conversation is never a web question: «Te doy permiso» was translated from the web (2026-12-05).
REPLY_RE = re.compile(r"^\W*(s[ií]|vale|ok(ay)?|no|gracias|thanks|thank you|yes|yep|adelante|perfecto|genial|claro|"
                      r"de acuerdo|hazlo|go ahead|go on|te doy (mi )?permiso|tienes mi permiso|you have my permission|"
                      r"i give you permission|d[eé]jalo|cancela|para)\b(\W+\w+){0,4}\W*$", re.I)
# Kibo is this app, always: never search the web for it (owner's rule, 2026-12-05: «Kibo es esto»).
KIBO_RE = re.compile(r"\bkibo\b", re.I)
# Who holds an office now changes: «¿Quién es el presidente del Gobierno?» (the on-device model said LOCAL)
OFFICE_RE = re.compile(r"\b(qui[eé]n(es)?\s+(es|son|manda|gobierna|dirige|lidera)|who\s+(is|are|runs|leads))\s+(el|la|"
                       r"los|las|the)?\s*(actual\w*\s+|current\s+)?(president\w*|primer\w* ministr\w*|prime minister|"
                       r"ceo|director\w*|entrenador\w*|coach|alcalde\w*|mayor|l[ií]der\w*|leader|gobierno|government)\b",
                       re.I)
LINK_RE = re.compile(r"https?://[^\s<>\"'»)\]]+")  # a link the owner pasted: read that page, don't search
NO_WEB_RE = re.compile(r"\b(sin (buscar|internet|mirar en internet|conexi[oó]n)|no (busques|mires|uses) (en )?"
                       r"(internet|la web)|without (searching|the internet|internet)|(don'?t|do not) search)\b", re.I)
NO_VAULT_RE = re.compile(r"\bsin (mirar|entrar|usar|consultar|buscar|leer|tirar|acceder|abrir)\b[^.?!]{0,30}?"
                         r"\b(vault|b[oó]veda|notas|archivos?|ficheros?|apuntes|wiki)\b|"
                         r"(solo|s[oó]lo) con (lo que sabes|tu conocimiento)|de tu propio conocimiento", re.I)
THINK_RE = re.compile(r"\b(piensa|pi[eé]nsalo|razona|reflexiona|paso a paso|en profundidad|a fondo|detenidamente)\b",
                      re.I)


# "Pídele a Claude que…", "pregúntale a ChatGPT…", "que lo haga Claude": the owner already chose the executor.
def _executor_names() -> str:
    from .executors import aliases
    names = aliases() or ["claude"]
    return "|".join(re.escape(a).replace(r"\ ", r" ?") for a in names)


_EX = rf"(?P<ex>{_executor_names()})\b"
# Every way of saying «ask/send it to X», including subjunctives («que le pidas a Claude»), infinitives and
# enclitics («mándaselo»). Typos («madnes») are fixed by _fix_typos before matching.
_ANY_VERB = (r"(?:p[ií]d(?:e|a|as|an|o|ir|iendo)|ped(?:ir|irle|irselo)|preg[uú]nt(?:a|e|es|ar)|"
             r"m[aá]nd(?:a|e|es|ar)|env[ií](?:a|e|es|ar)|p[aá]s(?:a|e|es|ar)|del[eé]g(?:a|ar)|delegu(?:e|es)|"
             r"consult(?:a|e|es|ar)|encarg(?:a|ar)|encargu(?:e|es))(?:le|les|selo|sela|selos|melo)?")
_VERB = (r"(?:p[ií]de|preg[uú]nta|dile|d[ií]|m[aá]nda|p[aá]sa|del[eé]ga|env[ií]a|encarga|encomi[eé]nda)"
         r"(?:le|selo|sela)?")
_TAIL = r"[\s,:]*(?:esto\s*[:,]?\s*)?(?:que\s+|para\s+que\s+|para\s+|y\s+)?"


def explicit_patterns(names: str) -> tuple[list[re.Pattern], re.Pattern]:
    """The ways of saying «ask X to…» for these names: (at the start, anywhere)."""
    ex = rf"(?P<ex>{names})\b"
    at_start = [
        # "pídele a ChatGPT que …" / "pásale esto a Claude: …"
        re.compile(rf"^\s*(?:kibo[,:]?\s+)?{_VERB}\s+(?:al?\s+)?{ex}{_TAIL}", re.I),
        # "pídele un workflow a ChatGPT sobre …": the task sits between the verb and the name
        re.compile(rf"^\s*(?:kibo[,:]?\s+)?{_VERB}\s+(?P<mid>.{{1,120}}?)\s+al?\s+{ex}{_TAIL}", re.I),
        # "usa Claude para …"
        re.compile(rf"^\s*(?:kibo[,:]?\s+)?(?:usa|utiliza|tira de|con)\s+(?:a\s+)?{ex}{_TAIL}", re.I),
    ]
    anywhere = re.compile(
        rf"(?:\b(?:se\s+lo\s+|se\s+la\s+|le\s+|me\s+lo\s+)?{_ANY_VERB}\s+(?:.{{0,120}}?\s+)?al?"
        rf"|\b(?:que|para\s+que)\s+(?:lo|la|me\s+lo|te\s+lo)?\s*(?:haga|resuelva|responda|conteste|revise|mire|"
        rf"escriba|programe|genere|solucione)|\bcon|\busando|\bv[ií]a)\s+{ex}", re.I)
    return at_start, anywhere


EXPLICIT, EXPLICIT_ANY = explicit_patterns(_executor_names())
VERB_FORMS = ["mandes", "mandas", "manda", "mandale", "mandaselo", "pidas", "pidele", "pide", "pideselo", "envies",
              "envia", "enviale", "enviaselo", "pases", "pasale", "pasaselo", "preguntale", "preguntes", "delegalo",
              "consultale", "claude", "chatgpt", "gemini", "codex"]


def _close(a: str, b: str) -> bool:
    """One edit apart, counting a swap of two neighbours as one («madnes» ~ «mandes», «cluade» ~ «claude»)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _fix_typos(text: str) -> str:
    def one(m: re.Match) -> str:
        w = m.group(0)
        n = fold(w)
        if len(n) < 5 or n in VERB_FORMS:
            return w
        return next((v for v in VERB_FORMS if _close(n, v)), w)
    return re.sub(r"[A-Za-zÁÉÍÓÚáéíóúÑñ]+", one, text)


def explicit_executor(request: str) -> tuple[str | None, str]:
    """(executor name from kibo.toml | None, the task without the 'pídele a Claude que' part)."""
    from .executors import by_alias
    request = _fix_typos(request)
    for rx in EXPLICIT:
        m = rx.match(request)
        if m:
            rest = " ".join(x for x in (m.groupdict().get("mid"), request[m.end():]) if x).strip(" ,:")
            rest = re.sub(r"^esto\b[\s,:]*", "", rest, flags=re.I)
            return by_alias(m.group("ex").replace(" ", "")).name, (rest[:1].upper() + rest[1:]) if rest else request
    m = EXPLICIT_ANY.search(request)
    if m:
        return by_alias(m.group("ex").replace(" ", "")).name, request
    return None, request


# «Analízalo tú primero y luego pídele a Claude…», «…a partir de tu propuesta»: Kibo does its part locally first and
# the external AI gets that analysis with the request.
LOCAL_FIRST = re.compile(
    r"\b(primero|antes)\s+(t[uú]\s+)?(lo\s+|la\s+)?(analiz|revis|estudi|le[eéa]|mir|pien[sz]|propon|resum)\w*|"
    r"\b(analiz|revis|estudi|le|mir|resum)\w*\s+t[uú]\b|\bt[uú]\s+primero\b|"
    r"\b(a partir|partiendo|bas[aá]ndo(te|se)|en base)\s+(de|en|a)\s+(tu|tus|lo que t[uú])\b|"
    r"\bcon\s+tu\s+(an[aá]lisis|propuesta|resumen|plan)\b|\bfirst\s+(you\s+)?(analy[sz]e|review|read)\b|"
    r"\bbased on your (analysis|proposal)\b", re.I)


def local_first(text: str) -> bool:
    return bool(LOCAL_FIRST.search(text))


@lru_cache(maxsize=64)  # asked by the folder check and again by the chat: one model call per message
def wants_web(text: str) -> str:
    """Why this question needs the internet, or "" if it doesn't. Explicit request → obvious wording → the Apple
    on-device model reads the sentence (≈0.3 s; it caught 61/61 in our tests where keywords missed
    «en la actualidad», «in the recent week», «search on internet»). Without that model, only the first two."""
    if NO_WEB_RE.search(text):
        return ""
    if LINK_RE.search(text):
        return "has pegado un enlace"
    if KIBO_RE.search(text) or REPLY_RE.search(text):
        return ""
    if EXPLICIT_WEB.search(text):
        return "lo has pedido"
    if CURRENT_RE.search(text) or OFFICE_RE.search(text):
        return "pregunta por algo actual"
    from . import npu
    return "Apple Intelligence: necesita datos actuales" if npu.needs_web(text) else ""


@dataclass
class Route:
    skill: str
    weight: str          # "routine" | "complex"
    delegate: bool
    reasons: list[str]
    tools: list[str] | None = None   # tool allowlist for this run (None = all)
    no_vault: bool = False           # the owner asked not to use the notes
    think: bool = False              # the owner asked to think it through
    web: object = None               # web.WebContext with current pages, when the question needs them
    no_web: str = ""                 # why it needed the web and could not have it (off in Ajustes, search failed)
    docs: bool = False               # about the document attached in the chat: answer from it, not the notes


def route(request: str, force_skill: str | None = None) -> Route:
    text = fold(request)
    reasons: list[str] = []
    skill = force_skill or next((s for s, words in SKILLS if any(w in text for w in words)), DEFAULT_SKILL)
    if skill == DEFAULT_SKILL and (m := CREATE_SKILL_RE.search(request)) and not FILE_WORDS.search(m.group(0)):
        skill = "create-skill"
    dyn_weight = None
    if force_skill:  # «/nombre»: the owner picked the skill, no keyword search
        reasons.append(f"skill /{force_skill} elegida por ti")
        from .skills import dynamic
        dyn_weight = next((sk["weight"] for sk in dynamic() if sk["name"] == force_skill), None)
    elif skill == DEFAULT_SKILL:  # the owner's own skills: picked by understanding their description
        from .skills import dynamic, match
        if found := match(request):
            skill = found
            dyn_weight = next((sk["weight"] for sk in dynamic() if sk["name"] == found), None)
    if not force_skill and skill == "propose-research" and EXPLICIT_WEB.search(request) and not re.search(
            r"propuesta|propon|aprend", text):  # «investiga en internet X»: answer it now with the web
        skill = DEFAULT_SKILL
    reasons.append(f"skill={skill}")

    delegate = any(w in text for w in DELEGATE_WORDS)
    if delegate:
        reasons.append("big code task → delegate")

    score = sum(1 for w in COMPLEX_WORDS if w in text)
    words = len(re.findall(r"\w+", text))
    if words > 60:
        score += 1
        reasons.append(f"long request ({words} words)")
    if skill in HEAVY_SKILLS or dyn_weight == "complex":
        score += 1
    if text.count("?") + len(re.findall(r"\b(y luego|despues|ademas|primero)\b", text)) >= 3:
        score += 1
        reasons.append("multi-step")
    weight = "complex" if score >= 1 else "routine"
    reasons.append(f"weight={weight} (score {score})")
    no_vault, think = bool(NO_VAULT_RE.search(request)), bool(THINK_RE.search(request))
    if no_vault:
        reasons.append("sin usar tus notas (lo pediste)")
    if think:
        reasons.append("razonando (lo pediste)")
        weight = "complex"  # the strongest model that fits in RAM
    return Route(skill, weight, delegate, reasons, no_vault=no_vault, think=think)
