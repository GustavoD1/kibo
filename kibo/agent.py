"""Profile choice and the PydanticAI agent over the vault MCP server."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

from pydantic_ai import Agent, capture_run_messages
from pydantic_ai.messages import PartDeltaEvent, PartStartEvent, TextPart, TextPartDelta, ToolCallPart
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from . import lang, memory, prompt, server, trajectory, ui
from .config import (TOOLS_DIR, BASE_URL, DEFAULT_PROFILE, PROFILES, PYTHON,
                     SAFETY_GB, VAULT, Profile)
from .router import DEFAULT_SKILL, Route

sys.path.insert(0, str(TOOLS_DIR))
from vaultlib import today_str  # noqa: E402


@dataclass
class Choice:
    profile: Profile
    free_gb: float
    note: str = ""


def choose_profile(route: Route, forced: str | None = None) -> Choice:
    """Routine → diario. Complex → foco only if RAM allows; otherwise diario with a note."""
    free = memory.available_gb()
    cur = server.current()
    # A model Kibo already has loaded is freed on switch, so it counts as available.
    usable = free + (cur["est_gb"] if cur else 0.0)
    wanted = forced or ("foco" if route.weight == "complex" else DEFAULT_PROFILE)
    prof = PROFILES[wanted]
    daily = PROFILES[DEFAULT_PROFILE]
    if wanted != DEFAULT_PROFILE and not server.downloaded(prof.model):
        why = (f"no encuentro el archivo {prof.model} de {prof.label}: uso {daily.label}." if prof.engine == "gguf"
               else f"{prof.label} no está descargado: uso {daily.label}. Descárgalo con «kibo setup --descargar».")
        return Choice(daily, usable, why)
    if usable >= prof.est_gb + SAFETY_GB:
        return Choice(prof, usable)
    missing = f" (faltan {prof.est_gb + SAFETY_GB - usable:.1f} GB)".replace(".", ",") if forced else ""
    if wanted != DEFAULT_PROFILE:
        short = f"{prof.est_gb + SAFETY_GB - usable:.1f}".replace(".", ",")
        return Choice(daily, usable, f"{prof.label} lo haría mejor, pero faltan {short} GB de memoria: lo hace "
                                     f"{daily.label}. Cierra apps si quieres usarlo.")
    return Choice(daily, usable, f"Aviso: solo {usable:.1f} GB libres; el modelo diario puede ir lento.{missing}")


TURNS = 6            # conversation memory: last turns, whichever model answered them
TURN_CHARS = 4000    # an answer longer than this is kept by its start and end
HISTORY_CHARS = 12000
HISTORY_MAX = 18000  # the history grows up to here, then it is cut back to HISTORY_CHARS and TURNS
FOLLOW_UP = re.compile(r"\b(es[eoa]s?|est[eoa]?s?|aquel(la|lo)?|lo anterior|lo de antes|antes|arriba|se lo|se la|"
                       r"el prompt|la respuesta|de d[oó]nde|has sacado|has dicho|me has dado|tu fuente|"
                       r"tu respuesta|lo que me (has|diste)|el mismo|la misma|otra vez|contin[uú]a|sigue|"
                       r"m[aá]s corto|m[aá]s largo|(h[aá]z|mej[oó]ra|c[aá]mbia|ampl[ií]a|res[uú]me|exp[lí]ica|"
                       r"trad[uú]ce|corr[ií]ge|reh[aá]z|ad[aá]pta|revi?sa|simpl[ií]fica|ac[oó]rta|al[aá]rga|"
                       r"p[aá]sa|conv[ií]erte|ord[eé]na|compl[eé]ta|b[uú]sca)(lo|la|los|las|me|melo|mela|selo))\b", re.I)


# «el word que te he pasado», «¿de quién es el libro?»: only looked at when a document is attached in the chat
DOC_REF = re.compile(r"\b(documento|doc|docx|word|pdf|archivo|fichero|adjunto|texto|libro|autor\w*|cap[ií]tulo|"
                     r"p[aá]gina|resumen|lectura)\b", re.I)
AND_THEN = re.compile(r"\s*[¿¡]?\s*(y|and)\s", re.I)  # «¿y quién fue el máximo goleador?» after the World Cup


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n * 2 // 3] + "\n[…]\n" + text[-n // 3:]


@dataclass
class Session:
    """What was said in this chat, model-agnostic: Qwen, Gemma, Apple and Claude all see the same turns."""
    turns: list[tuple[str, str]] = field(default_factory=list)
    folder: object = None             # core.Folder when the chat works inside a folder (Kibo Core)
    core_msgs: list | None = None     # last folder run incl. what it read, so follow-ups see the same files
    last_web: bool = False            # the last answer used the internet: a short follow-up searches again
    images: list = field(default_factory=list)  # paths of the last image turn: follow-ups see them again
    log: list = field(default_factory=list)     # every turn, unclipped: what «guarda este chat» copies
    files_dir: object = None          # the app chat's files folder: documents Kibo creates in a chat go there
    doc_folder: object = None         # core.Folder over files_dir, kept so «bórralo» / «cámbialo» reach it
    docs: str = ""                    # the documents last attached in the app's chat, apart from the owner's words
    docs_at: int = -1                 # len(log) when they were attached: that turn is about them
    chat: bool = True                 # False for the nightly close: no chat preferences in its prompt
    sent: dict = field(default_factory=dict)    # turn → what the model really got (question + hints), see messages()
    asked: tuple = ()                 # (question, what is being sent) of the turn under way
    private: bool = False             # holds project notes: nothing of this chat leaves the Mac (delegate.private)

    def about_docs(self, text: str) -> bool:
        """This turn is about the attached document: the turn it came with, a follow-up, or one that names it."""
        return bool(self.docs) and (self.docs_at == len(self.log) or self.follow_up(text) or bool(DOC_REF.search(text)))

    def remember(self, question: str, answer: str | None) -> None:
        if answer:
            turn = (question.strip(), _clip(answer.strip(), TURN_CHARS))
            self.turns = self.turns + [turn]
            if self.asked[:1] == turn[:1]:
                self.sent[turn] = self.asked[1]
            self.asked = ()
            # Cut several at once, never one per turn: while the start stays the same the model does not read it again
            if len(self.turns) > 2 * TURNS or sum(len(q) + len(a) for q, a in self.turns) > HISTORY_MAX:
                self.turns = self.recent()[-TURNS:]
                self.sent = {t: self.sent[t] for t in map(tuple, self.turns) if t in self.sent}
            self.log.append((question.strip(), answer.strip()))

    def recent(self, chars: int = HISTORY_CHARS) -> list[tuple[str, str]]:
        out, used = [], 0
        for q, a in reversed(self.turns):
            used += len(q) + len(a)
            if out and used > chars:
                break
            out.insert(0, (q, a))
        return out

    def transcript(self, chars: int = HISTORY_CHARS) -> str:
        return "\n\n".join(f"Owner: {q}\nKibo: {a}" for q, a in self.recent(chars))

    def messages(self) -> list:
        from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
        msgs: list = []
        for q, a in self.recent(HISTORY_MAX):  # word for word as it was sent: the server reuses what it already read
            msgs += [ModelRequest(parts=[UserPromptPart(content=self.sent.get((q, a), q))]),
                     ModelResponse(parts=[TextPart(content=a)])]
        return msgs

    def follow_up(self, text: str) -> bool:
        """Likely refers to an earlier turn ('mejora ese workflow', 'hazlo más corto')."""
        return bool(self.turns) and (bool(FOLLOW_UP.search(text) or AND_THEN.match(text)) or len(text.split()) <= 4)


def _agent(profile: Profile, skill: str, thinking: bool, tools: list[str] | None = None,
           prefs: bool = True) -> Agent:
    model = OpenAIChatModel(profile.model, provider=OpenAIProvider(base_url=BASE_URL, api_key="local"))
    toolset = None
    if tools is None or tools:  # [] = pure answer: notes were retrieved up front, nothing to call
        from pydantic_ai.mcp import MCPToolset, StdioTransport  # 0.3 s to import: not at start-up
        toolset = MCPToolset(StdioTransport(command=str(PYTHON), args=[str(TOOLS_DIR / "mcp_server.py")],
                                            cwd=str(VAULT), env=dict(os.environ)), max_retries=4)
    if tools:  # only the tools this skill needs: shorter prompt, fewer wrong picks
        allow = set(tools)
        toolset = toolset.filtered(lambda ctx, td: td.name in allow)
    return Agent(
        model,
        instructions=prompt.build(skill, today_str(), prefs),
        toolsets=[toolset] if toolset else [],
        retries=4,
        model_settings={"temperature": 0.3, "max_tokens": 12288 if thinking else 4096,  # reasoning needs room
                        "extra_body": {"chat_template_kwargs": {"enable_thinking": thinking}}},
    )


async def show_live(ctx, events) -> None:  # noqa: ARG001
    """pydantic-ai event handler: the answer on screen as the model writes it."""
    text = ""
    async for ev in events:
        if isinstance(ev, PartStartEvent) and isinstance(ev.part, TextPart):
            text = ev.part.content
        elif isinstance(ev, PartDeltaEvent) and isinstance(ev.delta, TextPartDelta):
            text += ev.delta.content_delta
        else:
            continue
        if text.strip():
            ui.partial(text)


def warm(profile: Profile, folder: str = "") -> None:
    """Get ready while the owner is still typing: the model in memory with its instructions read, and the notes index.
    2026-12-22: the first answer after opening Kibo took 6.7 s, 5 of them on this. In a folder (Core), 17 s: 1 to load
    the model and 16 to read 4,100 tokens of instructions, tools and the folder's file list."""
    import index

    from . import npu
    with server.model_lock(wait=False):
        server.ensure(profile, early=True)
        if folder:
            from pydantic_ai.usage import UsageLimits

            from . import core
            ws = core.open_folder(folder)
            core.Folder(ws, ws.overview()).agent_for(profile).run_sync(
                "hola", model_settings={"max_tokens": 1}, usage_limits=UsageLimits(request_limit=1))
            return
        index.build()
        index.query("hola")  # loads the search model
        npu.is_complex("hola")  # the first call to the Apple model is slow too
        _agent(profile, DEFAULT_SKILL, False, tools=[]).run_sync("hola", model_settings={"max_tokens": 1})


KNOWLEDGE = ("wiki/", "raw/inbox/", "raw/clips/", "raw/research/")  # not dictations, diary or proposals
NOTE_SCORE = 0.22   # minimum similarity for a note, questions about the owner (short, other-language profile)
TOPIC_SCORE = 0.40  # other questions: below this the 9B copies unrelated notes (2026-12-03, workflow test)
FIRST_PERSON = re.compile(r"\b(me|mi|mis|yo|m[ií]o|m[ií]a|conmigo|tengo|soy|estoy|"
                          r"i|my|mine|myself|i'm|i've|am)\b", re.I)  # Spanish + English


def with_notes(request: str, limit: int = 4) -> str:
    """Retrieve the relevant notes ourselves: small models sometimes skip searching and answer 'no lo sé'."""
    try:
        import index
        index.build()
        floor = NOTE_SCORE if FIRST_PERSON.search(request) else TOPIC_SCORE
        hits = [h for h in index.query(request, limit=limit + 4) if h["score"] >= floor
                and h["file"].startswith(KNOWLEDGE)][:limit]
    except Exception:  # noqa: BLE001
        return request
    blocks = [f"[[{h['file'][:-3]}]]\n{h['text']}" for h in hits]
    if FIRST_PERSON.search(request) and not any(h["file"] == "wiki/profile.md" for h in hits):
        # Questions about the owner: the profile is short and often in another language than the question.
        prof = VAULT / "wiki" / "profile.md"
        if prof.exists():
            body = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", prof.read_text(encoding="utf-8"), flags=re.S)
            blocks.insert(0, f"[[wiki/profile]]\n{body.strip()[:1500]}")
    if not blocks:
        return request
    notes = "\n\n".join(blocks)
    return (f"{request}\n\n(Notas del owner, que es quien te pregunta: lo que digan de él es sobre «ti/tu» al "
            f"responderle, p. ej. «te gusta», «tienes». Cítalas si las usas; ignóralas si no vienen al caso.)\n{notes}")


TOOLS_EXHAUSTED = re.compile(r"exceeded max retries|request_limit|Exceeded maximum retries", re.I)


@dataclass
class RunResult:
    answer: str
    tools: list[str]
    changes: list[str]
    bad_links: list[str]
    profile: str
    model: str
    seconds: float


def run(request: str, route: Route, choice: Choice, session: Session) -> RunResult:
    """Run one request on the local model. The UI decides how to show answer, sources and changes."""
    import time
    t0 = time.time()
    blocked = False
    if session.private:  # what it writes in the notes or the log reaches the nightly analyst, maybe an external AI
        from .planner import READING
        blocked = any(t not in READING for t in route.tools or [])
        route.tools = [t for t in route.tools or [] if t in READING]
    server.ensure(choice.profile)
    # The 9B "thinks" for minutes on complex prompts; long reasoning is reserved for the foco model.
    quiet = {} if session.chat else {"prefs": False}
    agent = _agent(choice.profile, route.skill,
                   thinking=route.think or (route.weight == "complex" and choice.profile.name == "foco"),
                   tools=route.tools, **quiet)
    instructions = prompt.build(route.skill, today_str(), session.chat)
    meta = dict(request=request, profile=choice.profile.name, model=choice.profile.model, skill=route.skill,
                weight=route.weight, instructions=instructions, tools=route.tools)
    from .skills import dynamic
    own = route.skill in {sk["name"] for sk in dynamic()}
    # 2026-12-06: «/prueba1» three times: a short repeat read as a follow-up («no repitas lo que ya dijiste») and
    # the model did something else each time. Asking for a skill again means doing it again.
    follow = session.follow_up(request) and not own  # the subject is in the earlier turns, not in the notes
    prompt_text = (with_notes(request) if route.skill == "query-vault" and not route.no_vault and not follow
                   and not route.docs else request)
    if route.no_vault:
        prompt_text += "\n\n(Responde solo con lo que sabes y razonando tú; no uses sus notas.)"
    if route.web is not None:
        prompt_text += "\n\n" + route.web.block
        if route.skill != "query-vault":  # 2026-12-05: «Lanza una búsqueda web» → web_search called 4× → failed
            prompt_text += ("\n\n(La búsqueda web de la skill ya está hecha: son los resultados de arriba. "
                            "No hay ninguna herramienta para buscar en internet; no la llames.)")
    elif route.no_web:  # 2026-12-05: with the web off it gave «hoy en Madrid 7 °C» from nowhere
        prompt_text += (f"\n\n(No has podido mirar internet: {route.no_web}. Si piden datos de hoy o recientes "
                        "—tiempo, precios, resultados, noticias—, di que no puedes saberlos ahora y no inventes "
                        "cifras; lo que sepas de antes, dilo avisando de que puede no estar al día.)")
    if follow:  # 2026-12-04: «háblame en más detalle» got the previous answer pasted again
        prompt_text += ("\n\n(Sigue la conversación: no repitas lo que ya dijiste; ve directo a lo nuevo que pide, "
                        "con datos concretos.)")
    if own:
        prompt_text += (f"\n\n(El owner te pide la skill «{route.skill}»: haz exactamente lo que dicen sus "
                        "instrucciones, aunque ya lo hicieras antes en esta conversación, y nada más.)")
    if blocked:
        prompt_text += "\n\n(En este chat no puedes escribir en sus notas: no digas que has guardado nada.)"
    prompt_text += lang.hint()
    session.asked = ()
    if route.skill == DEFAULT_SKILL and not (route.web or route.no_web or route.no_vault or route.docs or blocked) \
            and len(prompt_text) - len(request) < 600:  # short hints; notes and pages do not stay in the history
        session.asked = (request.strip(), prompt_text)
    before = _snapshot()
    server.touch(busy=True)
    with capture_run_messages() as captured:
        try:
            try:
                live = {"event_stream_handler": show_live} if route.tools == [] and ui.streams() else {}
                result = agent.run_sync(prompt_text, message_history=session.messages() or None, **live)
            except Exception as exc:
                if not TOOLS_EXHAUSTED.search(str(exc)) or route.tools == []:
                    raise
                # 2026-12-06: «Tool 'read_note' exceeded max retries count of 4» ended the reply. The tools
                # gave up, not the question: answer once more without them, with what the prompt already has.
                result = _agent(choice.profile, route.skill, thinking=False, tools=[], **quiet).run_sync(
                    prompt_text + "\n\n(Las herramientas han fallado: responde con lo que ya tienes, sin llamarlas.)",
                    message_history=session.messages() or None)
        except Exception as exc:
            server.touch(busy=False)  # report what really happened before failing
            changes = _diff(before, _snapshot())
            if not session.private:
                trajectory.record(**meta, messages=list(captured), answer=None, changes=changes, error=str(exc)[:500])
            err = RuntimeError(str(exc))
            err.changes = changes  # type: ignore[attr-defined]
            raise err from exc
    changes = _diff(before, _snapshot())
    if not session.private:
        trajectory.record(**meta, messages=result.all_messages(), answer=result.output, changes=changes)
    server.touch(busy=False)
    tools = [p.tool_name for m in result.new_messages() for p in getattr(m, "parts", [])
             if isinstance(p, ToolCallPart)]
    from . import web
    answer, _ = web.keep_real_links(result.output, web.seen_text(result.all_messages()))
    return RunResult(answer, tools, changes, bad_links(answer), choice.profile.name,
                     choice.profile.model, time.time() - t0)


WATCHED = ("wiki", "propuestas", "diario")


def _snapshot() -> dict[str, tuple[float, int]]:
    """mtime/size of every note the agent may write, to report what really changed."""
    snap = {}
    for root in WATCHED:
        for p in (VAULT / root).rglob("*.md"):
            st = p.stat()
            snap[p.relative_to(VAULT).as_posix()] = (st.st_mtime, st.st_size)
    return snap


def _diff(before: dict, after: dict) -> list[str]:
    created = [f"+{k}" for k in after if k not in before]
    changed = [f"~{k}" for k in after if k in before and after[k] != before[k]]
    removed = [f"-{k}" for k in before if k not in after]
    return sorted(created) + sorted(changed) + sorted(removed)


LINK_RE = re.compile(r"\[\[([^\[\]|#]+)(?:[|#][^\[\]]*)?\]\]")


def _link_exists(target: str) -> bool:
    t = target.strip().removesuffix(".md")
    if (VAULT / f"{t}.md").is_file():
        return True
    stem = t.rsplit("/", 1)[-1]  # Obsidian-style short link
    return any(p.stem == stem for p in VAULT.rglob(f"{stem}.md") if "privado" not in p.parts)


def bad_links(text: str) -> list[str]:
    """Small models sometimes invent note paths: every [[link]] that does not exist."""
    return sorted({m.group(1) for m in LINK_RE.finditer(text or "")
                   if not m.group(1).strip().startswith(("http://", "https://")) and not _link_exists(m.group(1))})


PRIVATE_LOG = "[privado] chat con notas de proyectos"


def log(request: str, action: str, tools: list[str], outcome: str = "ok", delegated_to: str = "",
        tokens_est: int = 0, proposal: str = "") -> None:
    from .delegate import private_chat
    if private_chat:  # the log goes to the nightly analyst, which may be an external AI
        request, action, proposal = PRIVATE_LOG, "A turn in a chat with project notes", ""
    args = [sys.executable, str(TOOLS_DIR / "log_action.py"), "add", "--request", request[:200],
            "--action", action[:300], "--outcome", outcome]
    if tools:
        args += ["--tools", ",".join(sorted(set(tools)))]
    if delegated_to:
        args += ["--delegated-to", delegated_to]
    if tokens_est:
        args += ["--tokens", str(tokens_est)]
    if proposal:
        args += ["--proposal", proposal]
    subprocess.run(args, cwd=VAULT, capture_output=True, text=True)
