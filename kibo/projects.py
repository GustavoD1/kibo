"""The owner's projects: one note each, listed without a model; asking about one attaches its note to the chat,
which from then on is private if the note lives outside the vault."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import delegate, ui
from .config import PROFILES, SETTINGS, VAULT
from .router import fold

SKIP_WORDS = {"el", "la", "los", "las", "lo", "un", "una", "unos", "unas", "de", "del", "con", "en", "mi", "mis", "tu",
              "the", "of", "app", "proyecto", "proyectos", "project", "web", "que", "por", "para"}
NEXT_TITLES = ("proximo paso", "siguiente", "pendiente", "next")
FIRST_SECTIONS = ("estado actual", "proximo paso", "pendiente")


@dataclass
class Project:
    slug: str
    title: str
    status: str
    updated: str
    summary: str
    next: str
    path: Path
    folder: Path | None
    private: bool


def _plain(text: str) -> str:
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    return " ".join(text.replace("**", "").replace("`", "").split())


def _clip(text: str, n: int) -> str:
    text = _plain(text)
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def _first_block(lines: list[str]) -> str:
    """The first list item or paragraph."""
    out: list[str] = []
    for line in lines:
        s = line.strip()
        item = re.match(r"(?:[-*+]|\d+[.)])\s+(?:\[.\]\s+)?(.*)", s)
        if not s or s.startswith("#"):
            if out:
                break
        elif item:
            if out:
                break
            out.append(item.group(1))
        else:
            out.append(s)
    return " ".join(out)


def _sections(body: str) -> list[tuple[str, str]]:
    """(folded heading, text with its heading); the preamble has no heading."""
    parts = re.split(r"(?m)^(?=#{2,}\s)", body)
    return [(fold(p.split("\n", 1)[0].lstrip("# ")) if p.startswith("##") else "", p) for p in parts]


def _meta(front: str, key: str) -> str:
    m = re.search(rf"(?m)^{key}:[ \t]*(.+)$", front)
    return m.group(1).strip().strip("\"'") if m else ""


def _split(text: str) -> tuple[str, str]:
    """(frontmatter, body), line by line: these notes' frontmatter is often not valid YAML."""
    m = re.match(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", text, re.S)
    return (m.group(1), text[m.end():]) if m else ("", text)


def _read(path: Path, index: str) -> Project:
    front, body = _split(path.read_text(encoding="utf-8"))
    slug = path.stem
    title = re.search(r"(?m)^#\s+(.+)$", body)
    listed = re.search(rf"(?m)^\s*[-*]\s*\[\[(?:[^\]|]*/)?{re.escape(slug)}(?:\|[^\]]*)?\]\]\s*[—–]"
                       r"[^—–\n]*[—–]\s*(.+?)[ \t]*(?:\([^()\n]*\d[^()\n]*\))?[ \t]*$", index)
    sections = _sections(body)
    nxt = next((_first_block(text.split("\n")[1:]) for want in NEXT_TITLES for head, text in sections
                if head.startswith(want)), "")
    updated = re.match(r"\d{4}-\d{2}-\d{2}", _meta(front, "updated"))
    folder = SETTINGS.get("projects", {}).get("folders", {}).get(slug)
    real = path.resolve()
    return Project(
        slug, _plain(title.group(1)) if title else slug, _meta(front, "status").lower(),
        updated.group(0) if updated else date.fromtimestamp(path.stat().st_mtime).isoformat(),
        _clip(listed.group(1) if listed else _first_block(body.split("\n")), 200), _clip(nxt, 280), path,
        Path(folder).expanduser() if folder else None, not real.is_relative_to(VAULT.resolve()))


def _private_path(p: Path) -> bool:
    return any("privado" in part.lower() for part in (*p.parts, *p.resolve().parts))


def note_dirs() -> list[Path]:
    notes = SETTINGS.get("projects", {}).get("notes") or [str(VAULT / "wiki" / "projects")]
    return [Path(d).expanduser() for d in ([notes] if isinstance(notes, str) else notes)]


def load() -> list[Project]:
    out = []
    for folder in note_dirs():
        if _private_path(folder):
            continue
        try:
            index = (folder / "_index.md").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            index = ""
        for path in sorted(folder.glob("*.md")):
            if path.name.startswith("_") or _private_path(path):
                continue
            try:
                out.append(_read(path, index))
            except (OSError, UnicodeDecodeError):
                continue
    out.sort(key=lambda p: p.updated, reverse=True)
    out.sort(key=lambda p: {"active": 0, "paused": 1}.get(p.status, 2))
    return out


# ---------- understanding the question ----------

LIST_RE = re.compile(
    r"\W*(?:y )?(?:(?:en )?que proyectos (?:ando|tengo|estoy|llevo)(?: (?:abiertos|activos|ahora|mismo|metido|en marcha))*"
    r"|(?:dime |ensename |muestrame |dame |cuales son )?(?:mis proyectos|(?:la |una )?lista de (?:mis )?proyectos)"
    r"(?: (?:abiertos|activos))?)\W*")
_START = r"^\W*(?:(?:y|vale|bueno|a ver)\b[\s,]*)?"
ASK_RES = [re.compile(_START + rx) for rx in (
    r"(?:por )?donde (?:ibamos|iba|ibas|vamos|voy) (?:con|en) (.+)",
    r"(?:retoma(?:mos)?|retomemos|retomar) (.+)",
    r"seguimos con (.+)",
    r"(?:como (?:va|vamos con|llevo|llevamos)) (.+)",
    r"que (?:falta|queda)(?: por hacer)? (?:en|con|de) (.+)",
    r"(?:dime |cual es )?(?:el )?proximo paso (?:de|en|con|para) (.+)",
)]
VOCATIVE = re.compile(r"^\W*(?:(?:oye|hey|eh|hola)\b[\s,]*)?(?:kibo\b[\s,:;.!]*)?", re.I)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", fold(text)) if len(w) >= 3 and w not in SKIP_WORDS}


def parse(text: str) -> Project | str | None:
    """"list", the project asked about, or None (the message goes its normal way)."""
    t = fold(VOCATIVE.sub("", text))
    if LIST_RE.fullmatch(t):
        return "list"
    m = next((m for rx in ASK_RES if (m := rx.match(t))), None)
    if not m:
        return None
    name, asked, every = m.group(1).strip(" ?!.¿¡"), _words(m.group(1)), load()
    if exact := next((p for p in every if name in (fold(p.title), fold(p.slug))), None):
        return exact
    scored = [(len(asked & _words(f"{p.slug} {p.title}")), fold(p.title).startswith(name), p.updated, p) for p in every]
    best = max((s for s in scored if s[0]), key=lambda s: s[:3], default=None)  # a tie: the one called that, then the newest
    return best[3] if best else None


# ---------- answering ----------

def _attachment(p: Project) -> str:
    from .core import DOC_CHARS
    front, body = _split(p.path.read_text(encoding="utf-8"))
    sections = _sections(body)
    first = [text for want in FIRST_SECTIONS for head, text in sections if head.startswith(want)]
    rest = [text for _, text in sections if text not in first]
    dates = f"status: {_meta(front, 'status')} · updated: {p.updated}\n"
    note = dates + "\n".join(x.strip() for x in first + rest if x.strip())
    return f"\n\n[Adjunto: {p.title}]\n{note[:DOC_CHARS]}"


def flow(found: Project | str, session, text: str, forced: str | None, answer) -> str | None:
    """answer: __main__.handle_one."""
    if found == "list":
        shown = [p for p in load() if p.status != "done"]
        out = "\n".join(f"- **{p.title}** ({p.updated}): {p.next or 'sin próximo paso anotado'}" for p in shown) \
            or "No tengo apuntado ningún proyecto activo ni en pausa."
        session.private = session.private or any(p.private for p in shown)  # their next steps are in the chat now
        ui.answer(out, "kibo", 0, keep_paths=True)
        return out
    try:
        session.docs = _attachment(found)
    except (OSError, UnicodeDecodeError) as exc:
        ui.error(f"No puedo leer la nota de {found.title}: {exc}")
        return None
    session.docs_at = len(session.log)
    session.private = session.private or found.private
    ask = f"{text}\n\n(Di dónde quedó y cuál es el próximo paso, según el documento adjunto.)"
    with delegate.private(session.private):
        return answer(ask, session, forced if forced in PROFILES else None, local_only=True,
                      force_skill="query-vault", docs=False, from_note=True)
