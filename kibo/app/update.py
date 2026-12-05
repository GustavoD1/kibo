"""Settings file edit and release lookup for the app's Settings page."""

from __future__ import annotations

import json
import os
import re
import tempfile
import tomllib
import urllib.request
from pathlib import Path

RELEASES = "https://api.github.com/repos/GustavoD1/kibo/releases/latest"


def wheel(version: str) -> str:
    """Kibo Core's wheel in the release of `version` (the shell installs the same one, `core_spec` in main.rs)."""
    return f"https://github.com/GustavoD1/kibo/releases/download/v{version}/kibo-{version}-py3-none-any.whl"


def write_web(enabled: bool, path: Path) -> None:
    """Set `enabled` inside [web], leaving every other line and comment as it was. Atomic; refuses a bad result."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    value = "true" if enabled else "false"
    head = re.search(r"^[ \t]*\[[ \t]*web[ \t]*\][ \t]*(#.*)?$", text, re.M)
    if not head:
        text += ("\n" if text and not text.endswith("\n") else "") + f"\n[web]\nenabled = {value}\n"
    else:
        nxt = re.search(r"^[ \t]*\[", text[head.end():], re.M)  # next table header ends [web]
        end = head.end() + nxt.start() if nxt else len(text)
        body, n = re.subn(r"^([ \t]*enabled[ \t]*=[ \t]*)[^#\n]*?([ \t]*#.*)?$",
                          lambda m: m[1] + value + (m[2] or ""), text[head.end():end], count=1, flags=re.M)
        if not n:
            body = f"\nenabled = {value}" + body
        text = text[:head.end()] + body + text[end:]
    try:
        ok = tomllib.loads(text)["web"]["enabled"] is enabled
    except (tomllib.TOMLDecodeError, KeyError, TypeError):
        ok = False
    if not ok:
        raise ValueError(f"No he podido cambiar {path.name}: el resultado no sería válido. Revísalo a mano.")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def latest() -> str:
    try:
        with urllib.request.urlopen(urllib.request.Request(RELEASES, headers={"User-Agent": "kibo"}), timeout=10) as r:
            return str(json.load(r)["tag_name"]).removeprefix("v")
    except Exception as e:  # noqa: BLE001  (offline, rate limit, bad JSON: all the same to the owner)
        raise RuntimeError(f"No he podido consultar GitHub: {e}") from e
