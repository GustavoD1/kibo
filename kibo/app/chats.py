"""Chats saved as JSON in the vault: VAULT/.kibo/chats/<mode>/<id>.json, attachments in files/<id>/."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field

from ..config import VAULT

log = logging.getLogger(__name__)
ROOT = VAULT / ".kibo" / "chats"
MODES = ("chat", "core")
DEFAULT_TITLE = "Nuevo chat"
_ID = re.compile(r"^[0-9a-f]{12}$")


@dataclass
class Chat:
    id: str
    mode: str
    title: str
    created: float
    updated: float
    folder: str | None = None
    messages: list[dict] = field(default_factory=list)
    turns: list[list[str]] = field(default_factory=list)
    archived: bool = False
    private: bool = False  # holds project notes (agent.Session.private)


def _check_mode(mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"modo desconocido: {mode!r}")


def _check_id(chat_id: str) -> None:
    if not isinstance(chat_id, str) or not _ID.match(chat_id):
        raise KeyError(chat_id)


def _write(path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def new(mode: str, folder: str | None = None) -> Chat:
    _check_mode(mode)
    now = time.time()
    return Chat(uuid.uuid4().hex[:12], mode, DEFAULT_TITLE, now, now, folder)


def save(chat: Chat, touch: bool = True) -> None:
    _check_id(chat.id)
    _check_mode(chat.mode)
    if chat.title == DEFAULT_TITLE:
        first = next((m["text"] for m in chat.messages if m.get("role") == "user"), "")
        chat.title = first.strip()[:60] or DEFAULT_TITLE
    if touch:
        chat.updated = time.time()
    _write(ROOT / chat.mode / f"{chat.id}.json", json.dumps(asdict(chat), ensure_ascii=False).encode())


def _find(chat_id: str):
    _check_id(chat_id)
    for mode in MODES:
        p = ROOT / mode / f"{chat_id}.json"
        if p.exists():
            return p
    raise KeyError(chat_id)


def load(chat_id: str) -> Chat:
    path = _find(chat_id)
    try:
        return Chat(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        log.warning("chat corrupto: %s", path)
        raise KeyError(chat_id) from None


def list_chats(mode: str, archived: bool = False) -> list[dict]:
    _check_mode(mode)
    out = []
    for p in (ROOT / mode).glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if bool(d.get("archived")) != archived:
                continue
            out.append({k: d[k] for k in ("id", "title", "updated", "folder")} | {"archived": archived})
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("chat corrupto, se omite: %s", p)
    return sorted(out, key=lambda c: c["updated"], reverse=True)


def update(chat_id: str, title: str | None = None, archived: bool | None = None) -> Chat:
    """Rename and/or (un)archive. Keeps `updated`, so the chat stays in its date group."""
    chat = load(chat_id)
    if title is not None:
        title = " ".join(title.split())
        if not 0 < len(title) <= 120:
            raise ValueError("El título debe tener entre 1 y 120 caracteres")
        chat.title = title
    if archived is not None:
        chat.archived = archived
    save(chat, touch=False)
    return chat


def delete(chat_id: str) -> None:
    _find(chat_id).unlink()
    shutil.rmtree(ROOT / "files" / chat_id, ignore_errors=True)


def usage_bytes() -> int:
    return sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file()) if ROOT.exists() else 0


def add_file(chat_id: str, name: str, data: bytes) -> str:
    _check_id(chat_id)
    base = re.split(r"[/\\]", name)[-1]
    if base in ("", ".", ".."):
        base = "archivo"
    folder = ROOT / "files" / chat_id
    stem, dot, ext = base.rpartition(".") if "." in base.lstrip(".") else (base, "", "")
    stored, n = base, 0
    while (folder / stored).exists():
        n += 1
        stored = f"{stem}-{n}{dot}{ext}"
    _write(folder / stored, data)
    return stored


def file_path(chat_id: str, name: str):
    """Stored file of a chat; only a plain name inside the chat's own files folder."""
    _check_id(chat_id)
    p = ROOT / "files" / chat_id / name
    if name != re.split(r"[/\\]", name)[-1] or name in ("", ".", "..") or not p.is_file():
        raise KeyError(name)
    return p


def notice_due() -> bool:
    return not (ROOT / ".notice-seen").exists()


def mark_notice_seen() -> None:
    _write(ROOT / ".notice-seen", b"")
