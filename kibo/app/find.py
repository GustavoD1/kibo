"""One search over projects, chats and notes, and the reading of a note. No model, nothing leaves the Mac."""

from __future__ import annotations

import json
import re
from bisect import bisect_left
from datetime import date
from pathlib import Path

from .. import projects
from ..config import VAULT
from . import chats
from vaultlib import fold, md_files  # on sys.path once `projects` is imported

PREFIXES = ("wiki", "raw", "diario", "propuestas")  # the only parts of the vault that hold notes
_cache: dict[Path, tuple[int, dict]] = {}  # path -> (mtime_ns, parsed), so typing does not reread every file


def _roots() -> list[tuple[str, Path, bool]]:
    """(noteId prefix, folder, is the vault): the vault and each notes folder outside it."""
    out = [("vault", VAULT, True)]
    for n, folder in enumerate(projects.note_dirs()):
        if not folder.resolve().is_relative_to(VAULT.resolve()) and not projects._private_path(folder):
            out.append((str(n), folder, False))
    return out


def _allowed(path: Path, root: Path, vault: bool) -> bool:
    """The only gate to a note: as written and with links resolved, it must be a visible .md inside its root."""
    try:
        for p, base in ((path, root), (path.resolve(), root.resolve())):
            parts = p.relative_to(base).parts
            if not parts or p.suffix.lower() != ".md" or any(x.startswith(".") for x in parts):
                return False
            if parts[0] not in PREFIXES if vault else any(x.startswith("_") for x in parts[:-1]):
                return False
        if not vault and path.resolve().is_relative_to(VAULT.resolve()):  # a notes folder that contains the vault
            return False
        return path.is_file() and not projects._private_path(path)
    except (OSError, ValueError, RuntimeError):
        return False


def note_id(path: Path) -> str | None:
    """The id that opens this file, or None if it may not be read."""
    real = path.resolve()
    for key, root, vault in _roots():
        if path.is_relative_to(root):
            p = path
        elif real.is_relative_to(root.resolve()):
            p = root / real.relative_to(root.resolve())
        else:
            continue
        if _allowed(p, root, vault):
            return f"{key}:{p.relative_to(root).as_posix()}"
    return None


def _plain(text: str) -> str:
    """One line without Markdown marks."""
    text = re.sub(r"!?\[([^\[\]]*)\]\([^()]*\)", r"\1", text)
    text = re.sub(r"(?m)^[ \t]*(?:#{1,6}|>|[-*+](?: \[.\])?|\d+[.)]|```\w*|\|?[-: |]{3,}\|?)(?=\s|$)", " ", text)
    return " ".join(re.sub(r"[*~|]+", " ", projects._plain(text)).split())  # pipes after the wikilinks


def _entry(title: str, source: str, **extra) -> dict:
    plain = _plain(source)
    return {"title": title, "plain": plain, "folded_title": fold(title), "folded": fold(plain), **extra}


def _cached(path: Path, parse) -> dict:
    mtime = path.stat().st_mtime_ns
    hit = _cache.get(path)
    if not hit or hit[0] != mtime:
        hit = _cache[path] = (mtime, parse(path))
    return hit[1]


def _parse_note(path: Path) -> dict:
    front, body = projects._split(path.read_text(encoding="utf-8"))
    head = re.match(r"\s*#[ \t]+(.+)\n?", body)  # only on top: further down it may be a comment in a code block
    if head:
        body = body[head.end():]
    updated = re.match(r"\d{4}-\d{2}-\d{2}", projects._meta(front, "updated"))
    return _entry(projects._plain(head.group(1)) if head else path.stem, body, text=body.strip(),
                  updated=updated.group(0) if updated else date.fromtimestamp(path.stat().st_mtime).isoformat())


def _parse_chat(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    return _entry(str(d["title"]), "\n".join(m["text"] for m in d.get("messages", [])), id=d["id"],
                  mode=path.parent.name, archived=bool(d.get("archived")), updated=float(d["updated"]))


def _matches(words: list[str], e: dict) -> bool:
    return all(w in e["folded_title"] or w in e["folded"] for w in words)


def _best(words: list[str], found: list[tuple[dict, object]], n: int) -> list[tuple[dict, object]]:
    """Title matches first, then the newest."""
    return sorted(found, key=lambda f: (all(w in f[0]["folded_title"] for w in words), f[0]["updated"]),
                  reverse=True)[:n]


def _snippet(words: list[str], e: dict) -> str:
    """About 140 characters around the first match."""
    plain = e["plain"]
    at = min((i for w in words if (i := e["folded"].find(w)) >= 0), default=0)
    at = bisect_left(range(len(plain)), at, key=lambda i: len(fold(plain[:i])))  # folding can change the length
    start = max(0, at - 50)
    if start:
        start = plain.find(" ", start, at) + 1 or start
    out = plain[start:start + 140]
    if start + 140 < len(plain):
        out = (out.rsplit(" ", 1)[0] if " " in out[at - start:] else out) + "…"
    return ("…" if start else "") + out


def _notes() -> dict[Path, tuple[Path, str]]:
    """Real path -> (path, root's name for `where`) of every readable note."""
    out: dict[Path, tuple[Path, str]] = {}
    for _, root, vault in _roots():
        for path in md_files(root) if vault else sorted(root.rglob("*.md")):
            if _allowed(path, root, vault):
                rel = path.parent.relative_to(root)
                out.setdefault(path.resolve(), (path, (rel if vault else Path(root.name) / rel).as_posix()))
    return out


def search(q: str) -> list[dict]:
    words = re.findall(r"\w+", fold(q))
    if len("".join(words)) < 2:
        return []

    found = []
    for p in projects.load():
        if not note_id(p.path):
            continue
        try:
            e = _cached(p.path, _parse_note)
        except (OSError, UnicodeDecodeError):
            continue
        e = {**e, "folded_title": fold(p.title), "folded": f"{fold(p.summary)} {e['folded']}", "updated": p.updated}
        if _matches(words, e):
            found.append((e, p))
    shown = _best(words, found, 5)
    out = [{"kind": "project", "id": p.slug, "title": p.title, "snippet": p.next or p.summary, "note": note_id(p.path)}
           for _, p in shown]
    taken = {p.path.resolve() for _, p in shown}

    found = []
    for mode in chats.MODES:
        for path in (chats.ROOT / mode).glob("*.json"):
            try:
                e = _cached(path, _parse_chat)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue
            if _matches(words, e):
                found.append((e, None))
    out += [{"kind": "chat", "id": e["id"], "title": e["title"], "snippet": _snippet(words, e), "mode": e["mode"],
             "archived": e["archived"]} for e, _ in _best(words, found, 8)]

    found = []
    for real, (path, where) in _notes().items():
        if real in taken:
            continue
        try:
            e = _cached(path, _parse_note)
        except (OSError, UnicodeDecodeError):
            continue
        if _matches(words, e):
            found.append((e, (path, where)))
    out += [{"kind": "note", "id": note_id(path), "title": e["title"], "snippet": _snippet(words, e), "where": where}
            for e, (path, where) in _best(words, found, 10)]
    return out


def note(ident: str) -> dict:
    key, _, rel = ident.partition(":")
    for k, root, vault in _roots():
        path = root / rel
        if k == key and rel and _allowed(path, root, vault):
            try:
                e = _cached(path, _parse_note)
            except (OSError, UnicodeDecodeError):
                break
            where = path.parent.relative_to(root)
            return {"id": ident, "title": e["title"], "text": e["text"], "updated": e["updated"],
                    "where": (where if vault else Path(root.name) / where).as_posix()}
    raise KeyError(ident)
