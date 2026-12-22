"""Engine paths and the owner's settings (kibo.toml in the vault). Defaults fit a 24 GB Apple Silicon Mac."""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent / "vaulttools"
sys.path.insert(0, str(TOOLS_DIR))
from vaultpath import NoVault, find_vault  # noqa: E402,F401

VAULT = find_vault()
os.environ["KIBO_VAULT"] = str(VAULT)  # child processes (MCP server, tools) use the same vault
STATE_DIR = VAULT / ".kibo"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "kibo"
PYTHON = Path(sys.executable)
SETTINGS_FILE = VAULT / "kibo.toml"
HOST, PORT = "127.0.0.1", 8080
BASE_URL = f"http://{HOST}:{PORT}/v1"


def _load() -> dict:
    try:
        return tomllib.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as exc:
        raise SystemExit(f"kibo.toml no es válido: {exc}") from exc


SETTINGS = _load()


@dataclass(frozen=True)
class Profile:
    name: str            # role: diario | foco | code
    model: str           # Hugging Face repo of an MLX model, or the path of a .gguf file (llama-server)
    est_gb: float        # peak memory while answering
    context: int
    description: str
    kv_bits: int | None = None  # KV cache quantization (not for Gemma 4's sliding-window cache)
    label: str = ""
    alias: str = ""      # '@alias' picks it for one message
    idle_minutes: int = 10
    note: str = ""       # shown with the model in the team view

    @property
    def engine(self) -> str:
        return "gguf" if self.model.endswith(".gguf") else "mlx"


DESCRIPTIONS = {"diario": "Routine tasks: search, summaries, tagging, short drafts.",
                "foco": "Harder tasks: analysis, planning, long syntheses. Needs most apps closed.",
                "code": "Kibo Core: reading and editing a project folder."}
_DEFAULT_MODELS = {
    "diario": {"model": "mlx-community/Qwen3.5-9B-4bit", "gb": 5.5, "label": "Qwen3.5 9B", "alias": "qwen",
               "kv_bits": 8, "idle_minutes": 20},
    "foco": {"model": "mlx-community/gemma-4-26b-a4b-it-4bit", "gb": 14.5, "label": "Gemma 4 26B",
             "alias": "gemma", "idle_minutes": 5},
}


def _profiles() -> dict[str, Profile]:
    models = {k: v for k, v in SETTINGS.get("models", {}).items() if isinstance(v, dict)} or _DEFAULT_MODELS
    return {role: Profile(role, m["model"], float(m.get("gb", 6)), int(m.get("context", 32768 if m["model"].endswith(".gguf") else 8192)),
                          DESCRIPTIONS.get(role, m.get("description", "")), m.get("kv_bits"),
                          m.get("label") or m["model"].rsplit("/", 1)[-1], m.get("alias", role),
                          int(m.get("idle_minutes", 10)), m.get("note", ""))
            for role, m in models.items()}


PROFILES = _profiles()
DEFAULT_PROFILE = SETTINGS.get("models", {}).get("default", "diario")
if DEFAULT_PROFILE not in PROFILES:
    DEFAULT_PROFILE = next(iter(PROFILES))
IDLE_MINUTES = {p.name: p.idle_minutes for p in PROFILES.values()}
SAFETY_GB = float(SETTINGS.get("safety_gb", 1.0))  # keep this much RAM free for the OS after loading a model
LANGUAGE = SETTINGS.get("language", "es")

_deleg = SETTINGS.get("delegation", {})
MAX_DELEGATIONS_PER_DAY = int(_deleg.get("daily_limit", 5))
# Nightly close analyst: an executor name (e.g. "claude") for the extensive analysis + skill candidates,
# or "local" for the on-device recap only. Falls back to local if the executor fails.
NIGHTLY_ANALYST = _deleg.get("nightly_analyst", "local")
# Web answers for current-information questions (AGENTS.md, "Web answers").
WEB_ANSWERS = bool(SETTINGS.get("web", {}).get("enabled", True))

# Phase 5: trained planner specialist (Qwen3-4B + LoRA). None = the Neural Engine planner.
# Setting a path changes Kibo's behaviour → only after an approved proposal (kind: system).
PLANNER_ADAPTER: str | None = SETTINGS.get("planner", {}).get("adapter") or None
