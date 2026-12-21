"""External AIs Kibo can delegate to, configured per owner in kibo.toml ([executors.<name>]).

Kinds:
  claude-code   Claude Code CLI (`claude -p`), JSON output with real token usage. Optional web search.
  codex-cli     OpenAI Codex CLI (`codex exec`), read-only sandbox, plain text.
  gemini-cli    Google Gemini CLI (`gemini -p`), plain text.
  agy-cli       Gemini through Antigravity's CLI (`agy -p`), JSON output; macOS only, inside sandbox-exec.
  manual        No CLI (ChatGPT, Gemini or Claude on the web, a free plan…): Kibo shows the prompt and copies it;
                the owner pastes it and can drop the answer in raw/inbox/.

Every executor runs in an empty temporary folder: it never sees the vault, only the briefing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import SETTINGS

KINDS = ("claude-code", "codex-cli", "gemini-cli", "agy-cli", "manual")
BINARIES = {"claude-code": "claude", "codex-cli": "codex", "gemini-cli": "gemini", "agy-cli": "agy"}

DEFAULTS = {
    "claude": {"kind": "claude-code", "label": "Claude", "aliases": ["claude"]},
    "chatgpt": {"kind": "manual", "label": "ChatGPT", "aliases": ["chatgpt", "chat gpt", "gpt"]},
}


@dataclass
class Executor:
    name: str
    kind: str
    label: str
    aliases: list[str] = field(default_factory=list)
    command: str = ""          # binary override (full path), else found on PATH
    web: bool = True           # may search the web when the question needs current information
    enabled: bool = True
    plan: str = ""             # shown to the owner, e.g. "plan Pro"
    model: str = ""            # agy-cli only: --model

    @property
    def automatic(self) -> bool:
        return self.kind != "manual"

    def binary(self) -> str | None:
        if not self.automatic:
            return None
        if self.command:
            return self.command if Path(self.command).exists() else shutil.which(self.command)
        name = BINARIES[self.kind]
        found = shutil.which(name)
        if found:
            return found
        for cand in (Path.home() / ".local/bin" / name, Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name):
            if cand.exists():  # launchd jobs run with a minimal PATH
                return str(cand)
        return None

    def available(self) -> bool:
        return self.enabled and (not self.automatic or self.binary() is not None)


@dataclass
class Usage:
    tokens: int = 0            # input + cache + output when the CLI reports it, else an estimate
    output: int = 0
    cost_usd: float = 0.0      # list-price equivalent (subscriptions are not billed per call)
    model: str = ""
    seconds: float = 0.0
    web_searches: int = 0
    estimated: bool = False

    def short(self) -> str:
        k = f"{self.tokens / 1000:.1f}k" if self.tokens >= 1000 else str(self.tokens)
        web = f" · {self.web_searches} búsqueda{'s' if self.web_searches != 1 else ''} web" if self.web_searches else ""
        return f"{'~' if self.estimated else ''}{k} tokens{web}"


def load() -> dict[str, Executor]:
    raw = SETTINGS.get("executors") or DEFAULTS
    out = {}
    for name, cfg in raw.items():
        if not isinstance(cfg, dict) or cfg.get("kind") not in KINDS:
            continue
        out[name] = Executor(name, cfg["kind"], cfg.get("label", name.capitalize()),
                             [a.lower() for a in cfg.get("aliases", [name])], cfg.get("command", ""),
                             bool(cfg.get("web", True)), bool(cfg.get("enabled", True)), cfg.get("plan", ""),
                             cfg.get("model", ""))
    return out


EXECUTORS = load()


def get(name: str | None) -> Executor | None:
    return EXECUTORS.get(name or "")


def by_alias(word: str) -> Executor | None:
    w = word.lower().replace(" ", "")
    return next((e for e in EXECUTORS.values()
                 if e.enabled and w in {e.name, *(a.replace(" ", "") for a in e.aliases)}), None)


def aliases() -> list[str]:
    return sorted({a for e in EXECUTORS.values() if e.enabled for a in [e.name, *e.aliases]}, key=len, reverse=True)


def default() -> Executor | None:
    """Executor for 'delégalo' and escalations: the configured one, else the first automatic one installed."""
    name = SETTINGS.get("delegation", {}).get("default")
    ex = get(name)
    if ex and ex.available():
        return ex
    return next((e for e in EXECUTORS.values() if e.automatic and e.available()), None)


def manual() -> Executor | None:
    return next((e for e in EXECUTORS.values() if e.kind == "manual" and e.enabled), None)


SYSTEM = ("Te consulta Kibo, el asistente local de su owner. Responde con lo que sabes, directamente, sin mencionar "
          "permisos, búsquedas web ni tu fecha de corte (solo si la pregunta depende de algo reciente, dilo en una "
          "frase al final).")
WEB_SYSTEM = ("Te consulta Kibo, el asistente local de su owner. Puedes buscar en internet: hazlo cuando la "
              "respuesta dependa de información actual (versiones, precios, noticias, fechas recientes) y da datos "
              "al día. Nunca pongas datos personales del owner en las búsquedas. Responde directo, sin hablar de "
              "permisos ni de tu fecha de corte, y termina con una línea «Fuentes:» con las URL que usaste.")


def run(ex: Executor, prompt: str, *, web: bool = False, max_turns: int = 1, timeout: int = 900,
        system: str | None = None) -> tuple[str, Usage]:
    """Send a prompt to an automatic executor, from an empty folder. Raises RuntimeError on failure."""
    binary = ex.binary()
    if not binary:
        raise RuntimeError(f"{ex.label} no está instalado ({BINARIES.get(ex.kind, ex.kind)} no aparece en el PATH)")
    web = web and ex.web
    system = system or (WEB_SYSTEM if web else SYSTEM)
    t0 = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        if ex.kind == "agy-cli":
            return _agy(ex, binary, prompt, timeout, system, str(Path(tmp).resolve()))
        if ex.kind == "claude-code":
            return _claude(binary, prompt, web, max_turns, timeout, system, tmp)
        if ex.kind == "codex-cli":
            out = Path(tmp) / "last.txt"
            proc = subprocess.run([binary, "exec", "--skip-git-repo-check", "--sandbox", "read-only",
                                   "--output-last-message", str(out), f"{system}\n\n{prompt}"],
                                  cwd=tmp, capture_output=True, text=True, timeout=timeout)
            text = out.read_text(encoding="utf-8").strip() if out.exists() else proc.stdout.strip()
        else:  # gemini-cli
            proc = subprocess.run([binary, "-p", f"{system}\n\n{prompt}"], cwd=tmp, capture_output=True, text=True,
                                  timeout=timeout)
            text = proc.stdout.strip()
    if proc.returncode != 0 or not text:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-300:] or f"{ex.label} failed")
    est = (len(prompt) + len(system) + len(text)) // 4
    return text, Usage(est, len(text) // 4, 0.0, ex.label, time.time() - t0, estimated=True)


AGY_NOTE = ("Contesta directamente en este mensaje: no crees planes ni archivos ni pidas aprobación.")


def sb_path(path: str | Path) -> str:
    """A resolved path as a quoted string of a sandbox-exec profile."""
    return '"' + str(Path(path).resolve()).replace("\\", "\\\\").replace('"', '\\"') + '"'


def agy_profile(tmp: str) -> str:
    """agy is an agent with tools: it may not read the owner's files, write outside its own state or open apps."""
    home = Path.home()
    sub = lambda *paths: " ".join(f"(subpath {sb_path(p)})" for p in paths)  # noqa: E731
    return "\n".join([
        "(version 1)", "(allow default)",
        f"(deny file-read* {sub(home, '/Volumes', '/Users/Shared', '/private/tmp', '/private/var/folders')})",
        f"(allow file-read* {sub(home / '.gemini', home / '.local/bin', home / 'Library/Keychains')} "
        f"(literal {sb_path(home)}) {sub(tmp)})",
        "(allow file-read-metadata)",
        "(deny file-write*)",
        f'(allow file-write* {sub(home / ".gemini", tmp)} (subpath "/dev"))',
        "(deny signal)", "(allow signal (target same-sandbox))",
        "(deny lsopen)", "(deny appleevent-send)", "(deny job-creation)",
        "(deny user-preference-read)", "(deny user-preference-write)",
        '(deny process-exec (literal "/usr/bin/open") (literal "/usr/bin/osascript") (literal "/bin/launchctl"))'])


def _agy(ex: Executor, binary: str, prompt: str, timeout: int, system: str, tmp: str) -> tuple[str, Usage]:
    sandbox = shutil.which("sandbox-exec")
    if not sandbox:
        raise RuntimeError(f"{ex.label} solo se ejecuta encerrado y aquí no hay sandbox-exec (macOS): no lo envío")
    argv = [sandbox, "-p", agy_profile(tmp), binary, "-p", f"{system} {AGY_NOTE}\n\n{prompt}", "--no-server",
            "--disable-slash-commands", "--output-format", "json", *(["--model", ex.model] if ex.model else [])]
    # a clean environment: nothing of the owner's shell (keys, tokens) goes in
    env = {k: v for k, v in os.environ.items() if k in ("HOME", "USER", "LOGNAME", "PATH", "LANG", "SHELL")} | {"TMPDIR": tmp}
    t0 = time.time()
    proc = subprocess.run(argv, cwd=tmp, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=timeout)
    data: dict = {}
    for m in re.finditer(r"\{", proc.stdout):  # a «warning: …» line may come first
        try:
            data = json.JSONDecoder().raw_decode(proc.stdout, m.start())[0]
            break
        except json.JSONDecodeError:
            continue
    text = str(data.get("response") or "").strip()
    if proc.returncode != 0 or data.get("status") != "SUCCESS" or not text:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-300:] or f"{ex.label} failed")
    u = data.get("usage") or {}
    return text, Usage(int(u.get("total_tokens") or 0), int(u.get("output_tokens") or 0), 0.0, ex.model or ex.label,
                       time.time() - t0, estimated=False)


def _claude(binary: str, prompt: str, web: bool, max_turns: int, timeout: int, system: str,
            cwd: str) -> tuple[str, Usage]:
    tools = ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch"] if web else ["--tools", ""]
    # Skip user plugins/skills/hooks: they add ~4.6k input tokens per call and Kibo needs none of them.
    proc = subprocess.run([binary, "-p", "--max-turns", str(8 if web else max_turns), *tools,
                           "--setting-sources", "project,local", "--disable-slash-commands",
                           "--output-format", "json", "--append-system-prompt", system],
                          input=prompt, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-300:] or "claude failed") from exc
    if data.get("is_error") or proc.returncode != 0:
        raise RuntimeError(str(data.get("result") or proc.stderr)[:300])
    u = data.get("usage", {})
    total = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                             "cache_read_input_tokens", "output_tokens"))
    usage = Usage(total, int(u.get("output_tokens") or 0), float(data.get("total_cost_usd") or 0),
                  next(iter(data.get("modelUsage", {})), "claude"), (data.get("duration_ms") or 0) / 1000,
                  int((u.get("server_tool_use") or {}).get("web_search_requests") or 0))
    return str(data.get("result", "")).strip(), usage
