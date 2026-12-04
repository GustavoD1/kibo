"""Where the owner's vault lives. Standard library only (the vault tools must run without the engine).

Order: $KIBO_VAULT → `vault = "..."` in ~/.config/kibo/config.toml → the nearest parent of the current
folder that looks like a Kibo vault (has AGENTS.md and sistema/).
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

CONFIG_FILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "kibo" / "config.toml"


class NoVault(RuntimeError):
    pass


def is_vault(path: Path) -> bool:
    return (path / "AGENTS.md").is_file() and (path / "sistema").is_dir()


def user_config() -> dict:
    try:
        return tomllib.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def find_vault(start: Path | None = None) -> Path:
    env = os.environ.get("KIBO_VAULT")
    if env:
        return Path(env).expanduser().resolve()
    configured = user_config().get("vault")
    if configured:
        return Path(configured).expanduser().resolve()
    here = (start or Path.cwd()).resolve()
    for cand in (here, *here.parents):
        if is_vault(cand):
            return cand
    raise NoVault("No encuentro tu vault. Crea uno con `kibo init <carpeta>` o indica su ruta en "
                  f"{CONFIG_FILE} (vault = \"...\") o en la variable KIBO_VAULT.")


def save_vault(path: Path) -> None:
    """Remember the vault in the user config (keeps other keys)."""
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    lines = [l for l in (CONFIG_FILE.read_text(encoding="utf-8").splitlines() if CONFIG_FILE.exists() else [])
             if not l.strip().startswith("vault")]
    lines.insert(0, f'vault = "{path.resolve()}"')
    CONFIG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
