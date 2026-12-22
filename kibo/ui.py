"""Terminal UI for Kibo: welcome screen, command menu, clean answers with a short model footer.

Answers hide file paths: citations become small numbers (¹ ²) and `/fuentes` lists them. Changes on disk,
routing details and warnings are one dim line under the answer; `/detalles` shows the full trace.
"""

from __future__ import annotations

import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from rich.console import Console
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console(highlight=False)
_sink = None  # another front end (the app) that receives what the terminal would print


def set_sink(sink: object | None) -> None:
    global _sink
    _sink = sink

ACCENT = "#4fd1a5"      # jade
BAND = "#e5484d"        # the headband red
HOOD = "#3b4252"
SKIN = "#e8c39e"
MARK = "▸"
from .config import PROFILES  # noqa: E402
from .executors import EXECUTORS  # noqa: E402
from . import worker  # noqa: E402

MODEL_LABEL = {"npu": "Apple Intelligence · Neural Engine", **{p.name: p.label for p in PROFILES.values()},
               **{e.name: e.label for e in EXECUTORS.values()}, "kibo": "Kibo",
               "opencode": "OpenCode"}
COMMANDS = {
    "/voz": "hablar en vez de escribir (atajo: Ctrl+R)",
    "/estado": "memoria libre y qué modelo está cargado",
    "/fuentes": "notas y cambios de la última respuesta",
    "/detalles": "activar/desactivar cómo decido (skill, herramientas, perfil)",
    "/mal": "corregir la última respuesta: /mal <qué hice mal>",
    "/bien": "decirme que lo hice bien: /bien <comentario>",
    "/plan": "planificar algo y hacerlo paso a paso en este chat: /plan <objetivo>",
    "/skills": "instalar las skills candidatas que marcaste",
    "/modelo": "elegir modelo (auto, apple, locales o IAs externas)",
    "/hablar": "activar/desactivar que lea las respuestas (atajo: Ctrl+T)",
    "/callar": "cortar la lectura en curso",
    "/limpiar": "limpiar la pantalla",
    "/nuevo": "empezar una conversación nueva (olvido lo hablado en este chat)",
    "/ayuda": "ver esta ayuda",
    "/salir": "salir (también Ctrl+D)",
}
SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
LINK_RE = re.compile(r"\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|([^\[\]]+))?\]\]")
PATH_RE = re.compile(r"`?((?:wiki|raw|propuestas|diario|sistema)/[\w./ -]+?)(?:\.md)?`?(?=[\s,.;:)»]|$)")


@dataclass
class Last:
    sources: list[str] = field(default_factory=list)   # vault paths and URLs
    changes: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)


last = Last()
settings = {"details": False, "speak": False, "model": "auto"}
ROLE_DESC = {"diario": "el de diario: rápido y fiable", "foco": "el más potente en local; cierra apps",
             "code": "para trabajar en carpetas (Kibo Core)"}
# What the owner can pick with /modelo or @alias (key → (label, description)), built from kibo.toml.
MODELS = {"auto": ("Auto", "elijo yo según la tarea y la memoria libre"),
          "apple": ("Apple Intelligence", "instantáneo, sin gastar RAM; respuestas cortas")}
MODEL_FORCE = {"auto": None, "apple": "npu"}
for _p in PROFILES.values():
    MODELS[_p.alias] = (_p.label, f"{ROLE_DESC.get(_p.name, _p.description)} (~{_p.est_gb:g} GB)")
    MODEL_FORCE[_p.alias] = _p.name
for _e in EXECUTORS.values():
    if _e.automatic and _e.enabled:
        MODELS[_e.name] = (_e.label, "en la nube, para lo más difícil" + (f"; gasta de tu {_e.plan}" if _e.plan else ""))
        MODEL_FORCE[_e.name] = _e.name
if worker.available()[0]:
    MODELS["opencode"] = ("OpenCode", "hace la obra en la carpeta abierta, encerrado en una copia")
    MODEL_FORCE["opencode"] = "opencode"


def human(path: str) -> str:
    stem = path.rstrip("/").rsplit("/", 1)[-1].removesuffix(".md")
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}-?", "", stem) or stem
    return stem.replace("-", " ").replace("_", " ")


DISCLAIMER = re.compile(
    r"^\s*(?:No (?:tengo|hay|encuentro|dispongo de|he encontrado|consta)[^.!?\n]*?"
    r"(?:notas|vault|guardad[ao]s?|registrad[ao]s?|apuntad[ao]s?)[^.!?\n]*?)"
    r"(?:[.:;]\s*|,\s*(?:pero|aunque|sin embargo)\s+|\s+pero\s+)", re.I)
NET_DISCLAIMER = re.compile(
    r"(?:^|(?<=[.!?]\s))[^.!?\n]*(?:no tengo acceso a internet|no puedo (?:acceder|consultar|navegar)[^.!?\n]*internet|"
    r"(?:mi|mis) (?:información|conocimientos?|datos)[^.!?\n]*(?:llega|llegan|actualizad|hasta|corte)|"
    r"fecha de corte|datos de entrenamiento|tiempo real)[^.!?\n]*[.!?]\s*", re.I)
LEAD_IN = re.compile(r"^\s*(?:Sin embargo|No obstante|Pero|Aun así),?\s+", re.I)


def drop_disclaimer(text: str) -> str:
    """'No tengo X guardado en tus notas, pero aquí tienes…' → 'Aquí tienes…' (only when real content follows).
    Also drops "no tengo acceso a internet / mi información llega hasta…" sentences anywhere."""
    stripped = NET_DISCLAIMER.sub("", text).strip()
    if len(stripped) >= 40:
        text = LEAD_IN.sub("", stripped)
        text = text[:1].upper() + text[1:]
    m = DISCLAIMER.match(text)
    if not m:
        return text
    rest = LEAD_IN.sub("", text[m.end():])
    if len(rest.strip()) < 60:  # nothing else to say: keep it (e.g. an unknown personal fact)
        return text
    return rest[:1].upper() + rest[1:]


def clean(text: str, keep_paths: bool = False) -> tuple[str, list[str]]:
    """[[path|alias]] → alias¹ ; bare paths → «name». Returns (text, ordered unique sources)."""
    sources: list[str] = []

    def num(path: str) -> str:
        path = path.strip().removesuffix(".md")
        if path not in sources:
            sources.append(path)
        return str(sources.index(path) + 1).translate(SUPERSCRIPT)

    def link(m: re.Match) -> str:
        path, alias = m.group(1), m.group(2)
        if alias:
            return f"{alias}{num(path)}"
        after = text[m.end():m.end() + 3].lstrip(" ")
        before = text[max(0, m.start() - 2):m.start()].rstrip(" ")
        citation = (not after or after[0] in ".,;:)]\n" or after.startswith("[[")
                    or (before[-1:] in ".!?:)" if before else True))
        return num(path) if citation else f"{human(path)}{num(path)}"  # inline mention keeps its name

    text = LINK_RE.sub(link, text)
    text = re.sub(r"\s+([⁰¹²³⁴⁵⁶⁷⁸⁹]+)", r"\1", text)  # "baloncesto ¹" → "baloncesto¹"
    if not keep_paths:  # Kibo Core shows file paths: they are what the owner works with
        text = PATH_RE.sub(lambda m: f"«{human(m.group(1))}»", text)
    text = re.sub(r"\n{0,2}(Fuentes?|Sources?):\s*(\n\s*[*-]\s*[⁰¹²³⁴⁵⁶⁷⁸⁹«][^\n]*)+", "", text)  # model-made lists
    text = re.sub(r"(?m)^\s*[*-]\s*[⁰¹²³⁴⁵⁶⁷⁸⁹]+\s*$", "", text)
    return text.strip(), sources


URL_RE = re.compile(r"https?://[^\s)\]>»,]+")


def _url_links(text: str, urls: list[str]) -> str:
    def rep(m: re.Match) -> str:
        u = m.group(1).strip()
        known = next((x for x in urls if x.rstrip("/") == u.rstrip("/")), None)
        if known is None:
            urls.append(u)
            known = u
        return f" [{urls.index(known) + 1}]"
    return re.sub(r"\s?\[\[(https?://[^\]|]+)(?:\|[^\]]*)?\]\]", rep, text)


def web_refs(body: str, sources: list[str], urls: list[str]) -> tuple[str, list[str]]:
    """[n] → superscripts after the vault ones; a trailing 'Fuentes: url…' block becomes sources too."""
    m = re.search(r"\n+\**(Fuentes|Sources|Referencias)\**:?\**\s*(.*)$", body, re.S | re.I)
    if m and URL_RE.search(m.group(2)):
        urls = urls + [u.rstrip(".") for u in URL_RE.findall(m.group(2)) if u.rstrip(".") not in urls]
        body = body[:m.start()].rstrip()

    def ref(mm: re.Match) -> str:
        out = ""
        for n in re.findall(r"\d+", mm.group(0)):
            i = int(n) - 1
            if 0 <= i < len(urls):
                if urls[i] not in sources:
                    sources.append(urls[i])
                out += str(sources.index(urls[i]) + 1).translate(SUPERSCRIPT)
        return out or mm.group(0)

    body = re.sub(r"\s?\[(\d+(?:\s*[,-]\s*\d+)*)\]", ref, body)
    for u in urls:  # URLs the answer pasted inline: keep as sources, show only the domain
        if u in body:
            if u not in sources:
                sources.append(u)
            body = body.replace(u, f"{urlparse_host(u)}{str(sources.index(u) + 1).translate(SUPERSCRIPT)}")
    return body, sources


def urlparse_host(u: str) -> str:
    from urllib.parse import urlparse
    return urlparse(u).netloc.removeprefix("www.")


def changes_line(changes: list[str]) -> str:
    new = sum(1 for c in changes if c.startswith("+"))
    mod = sum(1 for c in changes if c.startswith("~"))
    parts = []
    if new:
        parts.append(f"{new} nota{'s' if new > 1 else ''} nueva{'s' if new > 1 else ''}")
    if mod:
        parts.append(f"{mod} editada{'s' if mod > 1 else ''}")
    return "✎ " + ", ".join(parts) if parts else ""


def drop_links(text: str, bad: list[str]) -> str:
    """Remove citations to notes that do not exist (the model invented them)."""
    for b in bad:
        text = re.sub(r"\s*\[\[" + re.escape(b) + r"(?:[|#][^\]]*)?\]\]", "", text)
    return text


FAKE_DELEGATION = re.compile(
    r"\b(?:(?:lo|te lo|se lo|la) he (?:enviado|mandado|pasado|delegado)|he (?:enviado|mandado|pasado|delegado)\b"
    r"[^.\n]{0,40}\b(?:claude|chatgpt|gpt|gemini|codex)|respuesta de (?:claude|chatgpt|gemini|codex)|"
    r"(?:claude|chatgpt|gemini) (?:ha respondido|responde|ha generado|dice))", re.I)


def stray_links(text: str, urls: list[str]) -> list[str]:
    """Web addresses in a local model's answer that no search returned (Qwen once cited openai.com/index/gpt-4-5/
    without searching)."""
    found = [u.rstrip(".,;:)]»\"'") for u in re.findall(r"https?://[^\s<>\]\)]+", text)]
    return [u for u in dict.fromkeys(found) if not any(u.startswith(x.rstrip("/")) or x.startswith(u) for x in urls)]


def prepare_answer(text: str, model: str, changes: list[str] | None, warnings: list[str] | None,
                   trace: list[str] | None, bad: list[str] | None, urls: list[str] | None,
                   keep_paths: bool) -> tuple[str, list[str], list[str], list[str], list[str]]:
    """The cleaning shared by the terminal and the app: (body, sources, urls, warnings, trace). Updates `last`."""
    urls = list(urls or [])
    text = _url_links(text, urls)  # [[https://…]] (note-style citation of a web page) → [n]
    if bad:
        text = drop_links(text, bad)
        trace = [*(trace or []), f"citas inventadas eliminadas: {', '.join(bad)}"]
    text = re.sub(r"\$\\(rightarrow|to|Rightarrow)\$", "→", text)  # LaTeX arrows some models emit
    text = re.sub(r"\$\\(leftarrow|Leftarrow)\$", "←", text)
    body, sources = clean(drop_disclaimer(text), keep_paths)
    body, sources = web_refs(body, sources, urls or [])
    last.sources, last.changes, last.trace = sources or urls, changes or [], trace or []  # /fuentes: pages read
    if model not in EXECUTORS and FAKE_DELEGATION.search(text):
        warnings = [*(warnings or []), "Esto lo ha escrito un modelo local: no se ha enviado nada a otra IA. "
                    "Para enviarlo di «pídele a Claude que…» o elige el modelo con /modelo."]
    stray = [] if model in EXECUTORS else stray_links(text, urls)
    if stray:
        warnings = [*(warnings or []), ("No he buscado en internet para esto: " if not urls else
                    "Estos enlaces no salen de la búsqueda: ") + ", ".join(stray[:3]) + " puede(n) ser inventado(s)."]
    return body, sources, urls, list(warnings or []), list(trace or [])


_kept: list[dict] | None = None  # set while a plan step runs: its answer goes to the checklist, not the chat


@contextmanager
def answers_kept():
    """Answers given inside are collected (the same arguments ui.answer got) instead of shown."""
    global _kept
    before, _kept = _kept, []
    try:
        yield _kept
    finally:
        _kept = before


PLAN_MARK = {"done": "✓", "running": "▸", "pending": "○", "failed": "✗", "owner": "·", "rejected": "–", "manual": "·"}


def plan(title: str, steps: list[dict]) -> None:
    """A plan's checklist (title, who, status, result per step). The app draws one card that updates in place."""
    if _sink is not None:
        return _sink.plan(title, steps)
    console.print(f"\n  [bold]{title}[/]")
    for k, st in enumerate(steps, 1):
        style = {"done": "dim", "running": "bold"}.get(st["status"], "")
        who = "" if st["who"].startswith("Kibo") else f" → {st['who']}"
        console.print(f"  {PLAN_MARK.get(st['status'], '·')} {k}. {st['title']}{who}", style=style, markup=False)


def answer(text: str, model: str, seconds: float, changes: list[str] | None = None,
           warnings: list[str] | None = None, trace: list[str] | None = None, bad: list[str] | None = None,
           extra: str = "", urls: list[str] | None = None, keep_paths: bool = False) -> None:
    if _kept is not None:
        _kept.append(dict(text=text, model=model, seconds=seconds, changes=changes, warnings=warnings, trace=trace,
                          bad=bad, extra=extra, urls=urls, keep_paths=keep_paths))
        return
    if _sink is not None:
        return _sink.answer(text=text, model=model, seconds=seconds, changes=changes, warnings=warnings,
                            trace=trace, bad=bad, extra=extra, urls=urls, keep_paths=keep_paths)
    body, sources, urls, warnings, trace = prepare_answer(text, model, changes, warnings, trace, bad, urls, keep_paths)
    console.print()
    console.print(Padding(Markdown(body), (0, 2)))
    foot = Text()
    foot.append(f"  {MARK} ", style=ACCENT)
    foot.append(MODEL_LABEL.get(model, model), style="bold dim")
    foot.append(f" · {seconds:.1f} s", style="dim")
    if sources:
        foot.append(f" · {len(sources)} fuente{'s' if len(sources) > 1 else ''}", style="dim")
    elif urls:  # it searched but did not cite: say so instead of «sin fuentes · 🌐 internet»
        foot.append(f" · leyó {len(urls)} página{'s' if len(urls) > 1 else ''} (sin citarlas: /fuentes)", style="dim")
    elif model not in ("kibo",) and not keep_paths:
        foot.append(" · sin fuentes", style="dim")
    if extra:
        foot.append(f" · {extra}", style="dim")
    ch = changes_line(changes or [])
    if ch:
        foot.append(f" · {ch}", style="dim")
    console.print(foot)
    for w in warnings or []:
        console.print(f"  [yellow]⚠[/] [dim]{w}[/]")
    if settings["details"] and trace:
        console.print(Padding(Text("\n".join(trace), style="dim italic"), (0, 4)))


def changes(items: list[str]) -> None:
    """Files the owner just applied ("+", "~" or "-" before the path; "=" when /deshacer put it back).
    Only a front end with a sink shows them."""
    if _sink is not None:
        _sink.changes(items)


def info(msg: str) -> None:
    if _sink is not None:
        return _sink.info(msg)
    console.print(f"  [dim]{msg}[/]")


_noted: set[str] = set()


def note_once(note: str) -> None:
    """2026-12-10: «solo 2.2 GB libres» came out on every question and every plan step. The same warning (ignoring
    its numbers) is shown once per run; a different one shows."""
    key = re.sub(r"\d+(\.\d+)?", "#", note)
    if key not in _noted:
        _noted.add(key)
        info(note)


def warn(msg: str) -> None:
    if _sink is not None:
        return _sink.warn(msg)
    console.print(f"  [yellow]⚠[/] {msg}")


def error(msg: str) -> None:
    if _sink is not None:
        return _sink.error(msg)
    console.print(f"  [red]✗[/] {msg}")


def ok(msg: str) -> None:
    if _sink is not None:
        return _sink.ok(msg)
    console.print(f"  [green]✓[/] {msg}")


def step(i: int, n: int, text: str) -> None:  # noqa: D103
    if _sink is not None:
        return _sink.step(i, n, text)
    console.print(f"\n  [{ACCENT}]{i}/{n}[/] [bold]{text}[/]")


def panel(body: str, title: str = "", kind: str = "text", subtitle: str = "") -> None:
    """A framed block. kind: text | dim | diff. Title and subtitle may carry rich markup."""
    if _sink is not None:
        return _sink.panel(body, title, kind, subtitle)
    if kind == "diff":
        from rich.syntax import Syntax
        console.print(Panel(Syntax(body, "diff", theme="ansi_dark", word_wrap=True), title=title,
                            title_align="left", border_style="dim", padding=(0, 1)))
        return
    console.print(Panel(Text(body, style="dim" if kind == "dim" else ""), title=title, subtitle=subtitle or None,
                        border_style=ACCENT, padding=(1, 2)))


def say(text: str, style: str | None = None, pad: tuple[int, int] | None = None) -> None:
    """Print a line (rich markup). With `pad`, `text` is verbatim text with that padding and `style`."""
    if _sink is not None:
        return _sink.say(text)
    console.print(Padding(Text(text, style=style or ""), pad) if pad else text)


def clear() -> None:
    if _sink is not None:
        return _sink.clear()
    console.clear()


def interactive() -> bool:
    return _sink is not None or sys.stdin.isatty()


def streams() -> bool:
    """Somebody is watching this answer being written: the app, and not a plan step whose answer is kept apart."""
    return _sink is not None and _kept is None and hasattr(_sink, "partial")


def partial(text: str) -> None:
    """The answer so far (all of it, not the last words). The terminal prints it whole at the end."""
    if streams():
        _sink.partial(text)


def check_cancel() -> None:
    """With a sink: lets it raise when the user pressed stop. Terminal: nothing (Ctrl+C does it)."""
    if _sink is not None:
        _sink.check_cancel()


@contextmanager
def thinking(msg: str = "Pensando…"):
    check_cancel()
    if _sink is not None:
        with _sink.thinking(msg) as st:
            yield st
    else:
        with console.status(f"[dim]{msg}[/]", spinner="dots", spinner_style=ACCENT) as st:
            yield st
    check_cancel()


def ask(question: str, default: str = "", options: list[tuple[str, str]] | None = None) -> str:
    if _sink is not None:
        return _sink.ask(question, default, options)
    from rich.markup import escape
    try:  # escape: "[s/N]" would otherwise be read as a style tag and vanish
        return console.input(f"  [{ACCENT}]?[/] {escape(question)} ").strip().lower() or default
    except (EOFError, KeyboardInterrupt):
        console.print()
        return default


def show_sources() -> None:
    if not last.sources and not last.changes:
        info("La última respuesta no usó notas ni cambió nada.")
        return
    t = Table(show_header=False, box=None, padding=(0, 1))
    for i, s in enumerate(last.sources, 1):
        if s.startswith("http"):
            t.add_row(f"[{ACCENT}]{str(i).translate(SUPERSCRIPT)}[/]", urlparse_host(s), f"[dim]{s}[/]")
        else:
            t.add_row(f"[{ACCENT}]{str(i).translate(SUPERSCRIPT)}[/]", human(s), f"[dim]{s}.md[/]")
    labels = {"+": "nueva", "~": "editada", "-": "borrada"}
    for c in last.changes:
        t.add_row("[green]✎[/]", human(c[1:]), f"[dim]{labels.get(c[0], '')} · {c[1:]}[/]")
    console.print(Padding(t, (1, 2)))


def logo() -> Text:
    """Minimal ninja head: dark hood, eye slit, red headband with its knot tails."""
    H, B, E = f"{HOOD}", f"{BAND}", f"bold #1f2430 on {SKIN}"
    rows = [
        [("    ▄▄██████▄▄    ", H)],
        [("  ▄████████████▄  ", H)],
        [("  ", ""), ("▄▄▄▄▄▄▄▄▄▄▄▄▄▄", B), ("▄▖ ", B)],
        [("  ", ""), ("██", H), ("  ▀▀  ▀▀  ", E), ("██", H), ("▝▀▙", B)],
        [("  ", ""), ("▀████████████▀", H), ("  ▝", B)],
        [("    ▀▀██████▀▀    ", H)],
    ]
    t = Text()
    for row in rows:
        for txt, st in row:
            t.append(txt, style=st)
        t.append("\n")
    return t


def welcome(npu_ok: bool, model_loaded: str | None, free_gb: float,
            folder: tuple[str, str] | None = None) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style=f"bold {ACCENT}", no_wrap=True)
    grid.add_column(style="dim")
    shown = ("/voz", "/modelo", "/hablar", "/contexto", "/mal", "/ayuda") if folder else \
        ("/voz", "/modelo", "/hablar", "/fuentes", "/mal", "/ayuda")
    for cmd in shown:
        grid.add_row(cmd, COMMANDS[cmd])
    try_line = ("[dim]Prueba:[/] ¿qué hay en esta carpeta? · resúmeme informe.pdf · explícame src/app.py\n"
                if folder else "[dim]Prueba:[/] ¿qué sé sobre…? · apunta que… · crea una skill que… · cierra el día\n")
    tips = Text.from_markup(
        try_line +
        f"[dim]{'Neural Engine listo' if npu_ok else 'Neural Engine no disponible'} · "
        f"{free_gb:.1f} GB libres · modelo cargado: {model_loaded or 'ninguno'}[/]")
    body = Table.grid()
    head = Text()
    head.append("K I B O  C O R E", style=f"bold {ACCENT}")
    if folder:
        head.append(f"   📁 {folder[0]}", style="bold")
        body.add_row(head)
        body.add_row(Text(folder[1], style="dim"))
    else:
        head.append("   tu jefe de obra local", style="dim")
        body.add_row(head)
    body.add_row(Text(""))
    body.add_row(Text("Escribe lo que necesites, o pulsa / para ver los comandos:"))
    body.add_row(Padding(grid, (1, 0)))
    body.add_row(tips)
    top = Table.grid(padding=(0, 3))
    top.add_row(logo(), body)
    console.print(Panel(top, border_style=HOOD, padding=(1, 2)))


def help_screen() -> None:
    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_column(style=f"bold {ACCENT}", no_wrap=True)
    t.add_column(style="dim")
    for cmd, desc in COMMANDS.items():
        t.add_row(cmd, desc)
    t.add_row("", "")
    t.add_row("Ctrl+R", "hablar (igual que /voz)")
    t.add_row("Ctrl+T", "activar/desactivar que lea las respuestas")
    t.add_row("@modelo", "solo para una pregunta: " + ", ".join(f"@{k} …" for k in MODELS if k != "auto"))
    t.add_row("↑ ↓", "historial de lo que has escrito")
    t.add_row("frases", "«apunta que…», «crea una skill que…», «prefiero…», «cierra el día»")
    console.print(Padding(t, (1, 2)))


def pick_model() -> None:
    """Numbered list like Claude's model picker; the choice stays until changed."""
    t = Table(show_header=False, box=None, padding=(0, 2))
    keys = list(MODELS)
    for i, k in enumerate(keys, 1):
        label, desc = MODELS[k]
        cur = f"[{ACCENT}]●[/]" if settings["model"] == k else " "
        t.add_row(f"{cur} {i}", f"[bold]{label}[/]", f"[dim]{desc}[/]")
    console.print(Padding(t, (1, 2)))
    ans = ask(f"Elige 1-{len(keys)} (Enter = mantener {MODELS[settings['model']][0]})", "")
    if ans.isdigit() and 1 <= int(ans) <= len(keys):
        set_model(keys[int(ans) - 1])
    elif ans in MODELS:
        set_model(ans)


def set_model(key: str) -> None:
    settings["model"] = key
    ok(f"Modelo: {MODELS[key][0]}" + (" (decido yo en cada pregunta)" if key == "auto" else ""))


def status_table(free: float, npu_ok: bool, loaded: dict | None, profiles: dict, safety: float) -> None:
    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_column(style="dim", no_wrap=True)
    t.add_column()
    t.add_row("Memoria libre", f"{free:.1f} GB")
    t.add_row("Neural Engine", "[green]listo[/] (preguntas sencillas sin gastar RAM)" if npu_ok else "[red]no disponible[/]")
    t.add_row("Cargado ahora", MODEL_LABEL.get(loaded["profile"], loaded["profile"]) if loaded else "ninguno")
    for p in profiles.values():
        usable = free + (loaded["est_gb"] if loaded else 0)
        fits = usable >= p.est_gb + safety
        from .server import downloaded
        state = ("[green]cabe[/]" if fits else "[yellow]no cabe ahora[/]") if downloaded(p.model) else \
            "[yellow]no descargado[/] (kibo setup --descargar)"
        t.add_row(MODEL_LABEL.get(p.name, p.name), f"~{p.est_gb:g} GB · {state}")
    console.print(Padding(t, (1, 2)))


def toolbar_text(loaded: dict | None, free: float) -> str:
    choice = MODELS[settings["model"]][0]
    m = MODEL_LABEL.get(loaded["profile"], "") if loaded else "nada cargado"
    sound = "🔊 voz" if settings["speak"] else "🔇 voz"
    where = f" 📁 {settings['folder']} ·" if settings.get("folder") else ""
    return (f"{where} modelo: {choice} · {m} · {free:.1f} GB libres · {sound} (Ctrl+T) · Ctrl+R hablar · / comandos")


class Timer:
    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, *a):
        self.seconds = time.time() - self.t0
