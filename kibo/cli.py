"""`kibo` entry point. Subcommands that must work without a vault run here; everything else is the chat CLI.

    kibo init [carpeta]            create a vault from the template, pick models for this Mac's RAM
    kibo setup [--descargar] [--nightly HH:MM | --sin-cierre]   Neural Engine helper, models, nightly close
    kibo tool <name> [args…]       vault tools: search, status, new_note, log_action, lint, eval, index, mcp_server
    kibo serve [--port N] [--exit-with-parent]   local API + WebSocket for the desktop app (prints one JSON line: port, token…)
    kibo app                       open Kibo.app (installs it from the release if missing, after asking)
    kibo core [carpeta]            Kibo Core on another folder (plain `kibo` uses the current one)
    kibo [--estado | "pregunta" | …]   Kibo Core: the chat, on the current folder if any (see `kibo --help`)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

PKG = Path(__file__).resolve().parent
TOOLS = PKG / "vaulttools"
TEMPLATE = PKG / "template"
LANG_NAMES = {"es": "Spanish", "en": "English"}
APP_PATHS = (Path("/Applications/Kibo.app"), Path.home() / "Applications" / "Kibo.app")
RELEASES = "https://github.com/GustavoD1/kibo/releases/download"

# Quiet, offline by default: models are downloaded once by `kibo setup --descargar`.
for _k, _v in {"PYDANTIC_AI_NO_BANNER": "1", "TRANSFORMERS_VERBOSITY": "error",
               "TOKENIZERS_PARALLELISM": "false", "HF_HUB_OFFLINE": "1"}.items():
    os.environ.setdefault(_k, _v)


def _say(msg: str) -> None:
    print(f"  {msg}")


def detect_executors() -> str:
    """[executors] for kibo.toml: the AI CLIs installed on this machine + one manual web chat."""
    found = [("claude", "claude-code", "Claude", '["claude"]'),
             ("codex", "codex-cli", "Codex", '["codex", "chatgpt", "chat gpt", "gpt"]'),
             ("gemini", "agy-cli" if shutil.which("agy") else "gemini-cli", "Gemini", '["gemini"]')]
    out = ["# External AIs. kind: claude-code | codex-cli | gemini-cli | agy-cli (automatic, need their CLI and",
           "# logged in) or manual (Kibo shows the prompt and copies it; you paste it in the web chat).",
           "# 'pídele a <alias> que…' or '@<name>' sends a request to one of them."]
    have_chatgpt_cli = False
    for name, kind, label, aliases in found:
        installed = shutil.which("agy" if kind == "agy-cli" else name) is not None
        have_chatgpt_cli |= installed and name == "codex"
        out += [f"[executors.{name}]", f'kind = "{kind}"', f'label = "{label}"', f"aliases = {aliases}",
                f"enabled = {'true' if installed else 'false'}", 'plan = ""   # e.g. "plan Pro", shown with the usage', ""]
    if not have_chatgpt_cli:
        out += ["[executors.chatgpt]", 'kind = "manual"', 'label = "ChatGPT"', 'aliases = ["chatgpt", "chat gpt", "gpt"]',
                "enabled = true", ""]
    return "\n".join(out)


def settings_toml(lang: str) -> str:
    from .models import toml_for, total_ram_gb
    ram = total_ram_gb()
    default_ex = next((n for n in ("claude", "codex", "gemini") if shutil.which(n) or n == "gemini" and shutil.which("agy")), "")
    return "\n".join([
        f"# Kibo settings for this vault. Written by `kibo init` for a Mac with {ram:.0f} GB of RAM.",
        "# Edit freely; Kibo reads it on every start. Model sizes: see kibo/models.py in the engine.",
        f'language = "{lang}"',
        "safety_gb = 1.0   # RAM kept free for macOS after loading a model",
        "",
        toml_for(ram),
        "[delegation]",
        f'default = "{default_ex}"          # automatic AI for "delégalo" and escalations ("" = none)',
        "daily_limit = 5                  # calls per day to automatic AIs (all together); 0 = no limit",
        'nightly_analyst = "local"        # or an executor name for the nightly analysis (a standing approval)',
        "",
        "[web]",
        "enabled = true                   # current-information questions may search the web (AGENTS.md)",
        "",
        "[voice]",
        'language = "auto"                # dictation language: auto-detected, or fix one ("es", "en"…)',
        "english = []                     # extra English words the Spanish voice should pronounce in English",
        "spanish = []                     # words it wrongly takes for English",
        "",
        detect_executors(),
    ])


def _remember(target: Path) -> None:
    """Point Kibo at `target`, unless that would quietly move it off another vault (2026-12-05: a test vault made
    with KIBO_VAULT set repointed the owner's Kibo.app)."""
    from .vaulttools.vaultpath import CONFIG_FILE, is_vault, save_vault, user_config
    if os.environ.get("KIBO_VAULT"):
        _say(f"KIBO_VAULT está puesta: no cambio el vault de {CONFIG_FILE}.")
        return
    cur = user_config().get("vault")
    if cur and Path(cur).expanduser().resolve() != target and is_vault(Path(cur).expanduser()):
        _say(f"Kibo sigue usando {cur}. Para usar el nuevo, pon vault = \"{target}\" en {CONFIG_FILE}.")
        return
    save_vault(target)


def init(args: list[str]) -> int:
    from .vaulttools.vaultpath import is_vault
    target = Path(args[0] if args else Path.home() / "kibo-vault").expanduser().resolve()
    lang = "es"
    if target.exists() and any(target.iterdir()):
        if is_vault(target):
            _say(f"{target} ya es un vault de Kibo: lo uso tal cual.")
            _remember(target)
            return 0
        _say(f"{target} no está vacía. Elige una carpeta nueva o vacía.")
        return 1
    shutil.copytree(TEMPLATE, target, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    today = date.today().isoformat()
    for p in target.rglob("*.md"):
        text = p.read_text(encoding="utf-8")
        if "{{" in text:
            p.write_text(text.replace("{{date}}", today).replace("{{language_name}}", LANG_NAMES[lang]),
                         encoding="utf-8")
    (target / "kibo.toml").write_text(settings_toml(lang), encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=target)
    subprocess.run(["git", "add", "-A"], cwd=target)
    subprocess.run(["git", "commit", "-q", "-m", "Kibo vault created by kibo init"], cwd=target,
                   capture_output=True)
    _remember(target)
    _say(f"✓ Vault creado en {target}")
    _say("  Revisa kibo.toml (modelos e IAs externas) y rellena wiki/profile.md, o dile a Kibo «conóceme».")
    _say("  Siguiente paso: kibo setup --descargar   (descarga los modelos locales; tarda un rato)")
    return 0


def tool(args: list[str]) -> int:
    if not args or args[0].startswith("_") or not (TOOLS / f"{args[0]}.py").exists():
        names = sorted(p.stem for p in TOOLS.glob("*.py")
                       if not p.stem.startswith("_") and p.stem not in ("vaultlib", "vaultpath", "vault_guard"))
        _say("Uso: kibo tool <" + "|".join(names) + "> [args…]")
        return 2
    return subprocess.run([sys.executable, str(TOOLS / f"{args[0]}.py"), *args[1:]]).returncode


def exit_with_parent(ppid: int, interval: float = 1.0, getppid=os.getppid, stop=None) -> None:
    """Block until the process that started us is gone (we get re-parented), then SIGTERM ourselves: the same
    graceful shutdown as a normal quit, so a killed or crashed Kibo.app never leaves `kibo serve` behind."""
    import signal
    import time
    while getppid() == ppid:
        time.sleep(interval)
    (stop or (lambda: os.kill(os.getpid(), signal.SIGTERM)))()


def serve(args: list[str], open_browser: bool = False) -> int:
    """Local API for the desktop app: one JSON line {port, token, version, pid} on stdout, then serve until SIGTERM."""
    import json
    import secrets
    import socket
    from . import version as kibo_version

    import uvicorn

    from .app.api import create_app
    sock = socket.socket()  # keep the bound socket for uvicorn: no race between picking and binding the port
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", int(args[args.index("--port") + 1]) if "--port" in args else 0))
    port = sock.getsockname()[1]
    sock.listen(128)  # before the JSON line: a client that connects right away is queued, not refused
    token = secrets.token_urlsafe(32)
    app = create_app(token)
    if "--exit-with-parent" in args:  # Kibo.app passes it
        import threading
        threading.Thread(target=exit_with_parent, args=(os.getppid(),), daemon=True).start()
    print(json.dumps({"port": port, "token": token, "version": kibo_version(), "pid": os.getpid()}), flush=True)
    if open_browser:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{port}/?t={token}")
    uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=3)).run(sockets=[sock])
    return 0


def install_app(version: str) -> Path | None:
    """After asking, copy Kibo.app of this exact version from its release's .dmg into ~/Applications.
    A download made by Python carries no quarantine flag, so the unsigned app opens without Gatekeeper's warning."""
    import tempfile
    import urllib.request
    dest = APP_PATHS[1]
    try:
        reply = input(f"  Kibo.app no está instalada. ¿Descargo la v{version} y la instalo en {dest.parent}? [s/N] ")
    except EOFError:
        reply = ""
    if reply.strip().lower() not in ("s", "si", "sí", "y", "yes"):
        return None
    url = f"{RELEASES}/v{version}/Kibo_{version}_aarch64.dmg"
    with tempfile.TemporaryDirectory() as tmp:
        dmg, mnt = Path(tmp) / "Kibo.dmg", Path(tmp) / "mnt"
        try:
            _say("Descargando Kibo.app…")
            urllib.request.urlretrieve(url, dmg)
            subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mnt), str(dmg)],
                           check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError) as exc:  # offline, no release for this version, bad .dmg
            _say(f"No pude descargar {url}: {exc}")
            return None
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ditto", str(mnt / "Kibo.app"), str(dest)], check=True)
        finally:
            subprocess.run(["hdiutil", "detach", str(mnt)], capture_output=True)
    _say(f"✓ Kibo.app instalada en {dest}")
    return dest


def app(args: list[str]) -> int:
    """Open Kibo.app, installing it from the release if missing. Without it, serve the same interface in the browser."""
    from . import version as kibo_version
    found = next((p for p in APP_PATHS if p.is_dir()), None) or install_app(kibo_version())
    if found:
        return subprocess.run(["open", str(found)]).returncode
    _say("Abro la interfaz en el navegador; Ctrl+C aquí para cerrarla.")
    return serve(args, open_browser=True)


def setup(args: list[str]) -> int:
    from .config import DATA_DIR, PROFILES, VAULT
    rc = 0
    # 1. Apple's on-device model helper (Neural Engine), macOS 26+ with Xcode command line tools.
    swift = next((p for p in (PKG / "native" / "afm" / "afm.swift", PKG.parent / "native" / "afm" / "afm.swift") if p.exists()), PKG / "native" / "afm" / "afm.swift")
    afm = DATA_DIR / "bin" / "afm"
    if sys.platform == "darwin" and shutil.which("swiftc") and swift.exists():
        afm.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["swiftc", "-O", "-parse-as-library", str(swift), "-o", str(afm)],
                           capture_output=True, text=True)
        _say("✓ Neural Engine listo" if r.returncode == 0 else f"· Neural Engine no disponible: {r.stderr[-200:]}")
    else:
        _say("· Neural Engine: necesita macOS en Apple Silicon y swiftc (xcode-select --install). Opcional.")
    # 2. Local models.
    if "--descargar" in args:
        os.environ["HF_HUB_OFFLINE"] = "0"
        from huggingface_hub import snapshot_download
        for p in PROFILES.values():
            if p.engine == "gguf":
                missing = "" if Path(p.model).expanduser().is_file() else f" (no encuentro {p.model})"
                _say(f"{p.label}: archivo local, no se descarga{missing}")
                continue
            _say(f"Descargando {p.label} ({p.model}, ~{p.est_gb:g} GB en memoria)…")
            snapshot_download(p.model)
        _say("Descargando el modelo de búsqueda semántica (EmbeddingGemma)…")
        from .vaulttools import index as _ix
        snapshot_download(_ix.EMBED_MODEL)
        _say("Descargando las voces para leer las respuestas (Piper)…")
        from huggingface_hub import hf_hub_download

        from .voice import PIPER_DIR, VOICES
        for rel in VOICES.values():
            for f in (rel, rel + ".json"):
                hf_hub_download("rhasspy/piper-voices", f, local_dir=PIPER_DIR)
        _say("✓ Modelos descargados")
        if not shutil.which("whisperkit-cli"):
            _say("· Dictado: brew install whisperkit-cli  (la primera vez descarga Whisper, ~630 MB). Opcional.")
    else:
        _say("· Modelos: kibo setup --descargar  (" + ", ".join(f"{p.label} ~{p.est_gb:g} GB" for p in PROFILES.values()) + ")")
    # 3. Nightly close (launchd).
    agents = Path.home() / "Library" / "LaunchAgents"
    plist = agents / "com.kibo.consolidate.plist"
    if "--sin-cierre" in args and plist.exists():
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        plist.unlink()
        _say("✓ Cierre nocturno desactivado")
    if "--nightly" in args:
        hh, mm = (args[args.index("--nightly") + 1].split(":") + ["0"])[:2]
        kibo_bin = shutil.which("kibo") or sys.argv[0]
        path = ":".join(dict.fromkeys([str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin",
                                       "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
        text = (PKG / "resources" / "com.kibo.consolidate.plist").read_text()
        for k, v in {"kibo": kibo_bin, "vault": str(VAULT), "hour": str(int(hh)), "minute": str(int(mm)),
                     "path": path}.items():
            text = text.replace("{{" + k + "}}", v)
        agents.mkdir(parents=True, exist_ok=True)
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        plist.write_text(text)
        rc = subprocess.run(["launchctl", "load", str(plist)]).returncode
        _say(f"✓ Cierre nocturno cada día a las {int(hh):02d}:{int(mm):02d}" if rc == 0 else "· No pude activar launchd")
    return rc


def main() -> int:
    argv = sys.argv[1:]
    cmd = argv[0] if argv else ""
    try:
        if cmd == "init":
            return init(argv[1:])
        if cmd == "tool":
            return tool(argv[1:])
        if cmd == "serve":
            return serve(argv[1:])
        if cmd == "app":
            return app(argv[1:])
        if cmd == "setup":
            return setup(argv[1:])
        if cmd == "core":
            from .core import main as core_main
            return core_main(argv[1:])
        from .__main__ import main as chat_main
        return chat_main()
    except KeyboardInterrupt:  # Ctrl+C outside the chat loop (one-shot, startup): a clean line, no traceback
        print("\n  Cancelado.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        from .vaulttools.vaultpath import NoVault
        if isinstance(exc, NoVault) or isinstance(getattr(exc, "__cause__", None), NoVault):
            print(f"  {exc}", file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
