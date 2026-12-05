"""Settings file edit and release lookup for the app's Settings page."""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

RELEASES = "https://api.github.com/repos/GustavoD1/kibo/releases/latest"


def write_web(enabled: bool, path: Path) -> None:
    """Set `enabled` inside [web], leaving every other line and comment as it was."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    value = "true" if enabled else "false"
    head = re.search(r"^\[web\][ \t]*(#.*)?$", text, re.M)
    if not head:
        text += ("\n" if text and not text.endswith("\n") else "") + f"\n[web]\nenabled = {value}\n"
    else:
        nxt = re.search(r"^\[", text[head.end():], re.M)
        end = head.end() + nxt.start() if nxt else len(text)
        body, n = re.subn(r"^enabled[ \t]*=.*$", f"enabled = {value}", text[head.end():end], count=1, flags=re.M)
        if not n:
            body = f"\nenabled = {value}" + body
        text = text[:head.end()] + body + text[end:]
    path.write_text(text, encoding="utf-8")


def latest() -> str:
    try:
        with urllib.request.urlopen(urllib.request.Request(RELEASES, headers={"User-Agent": "kibo"}), timeout=10) as r:
            return str(json.load(r)["tag_name"]).removeprefix("v")
    except Exception as e:  # noqa: BLE001  (offline, rate limit, bad JSON: all the same to the owner)
        raise RuntimeError(f"No he podido consultar GitHub: {e}") from e
