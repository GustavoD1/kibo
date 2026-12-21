"""OpenCode, locked up: it works on a copy of the open folder, inside sandbox-exec, with no network but the local
model; what it changed comes back as proposals that need the owner's yes (edits.review)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import router
from .config import PORT, PROFILES, SAFETY_GB, SETTINGS
from .executors import sb_path

MINUTES = float(SETTINGS.get("worker", {}).get("minutes", 20))
MAX_FILES = 5000
MAX_BYTES = 300 * 1024 * 1024
MAX_CHANGES = 60
CLONED = (".venv", "venv", "node_modules")
RULES = ("Normas: trabaja solo en esta carpeta; si hay pruebas, ejecútalas (`python -m pytest`, no `pytest`); sin "
         "internet ni instalar nada; no uses git; al acabar resume en español, en pocas líneas, qué cambiaste y qué "
         "comprobaste.")

_NAME = r"open\s?code"
_EXPLICIT, _ANY = router.explicit_patterns(_NAME)
_QUESTION = re.compile(r"^\W*¿\s*(qu[eé]|c[oó]mo|cu[aá]\w+|d[oó]nde|por qu[eé])\b", re.I)  # about OpenCode, not for it
# «con OpenCode» alone is a mention («compara Cursor con OpenCode»): it takes an order to work on something
_WITH = re.compile(r"(?:con|usando|v[ií]a)\b", re.I)
_ORDER = re.compile(
    r"^\W*(?:(?:oye|kibo|vale|ahora|venga|porfa|por favor|quiero que|necesito que|puedes)\b[\s,:]*)*(?:me\s+)?"
    r"(?:arregl|corrig|corrij|haz\b|hac|hag|cre[aeé]|añad|agreg|cambi|modifi|refactori|reescrib|escrib|implement|program|"
    r"complet|termin|acab|actuali|quit|elimin|borr|renombr|mejor|optimi|migr|prueb|prob|ejecut|document|limpi|"
    r"resuelv|resolv|solucion)", re.I)
_COMPARES = re.compile(r"\b(?:compar|diferenci|problema|frente a|versus|vs)", re.I)
_VOCATIVE = re.compile(rf"^\s*(?:(?:oye\s+)?kibo[,:]?\s+)?(?:oye\s+)?{_NAME}\s*[,:]\s*", re.I)


def binary() -> str | None:
    return shutil.which("opencode") or next(
        (str(p) for p in (Path("/opt/homebrew/bin/opencode"), Path("/usr/local/bin/opencode"),
                          Path.home() / ".opencode/bin/opencode") if p.exists()), None)


def available() -> tuple[bool, str]:
    if sys.platform != "darwin" or not shutil.which("sandbox-exec"):
        return False, "OpenCode solo trabaja en macOS (necesita sandbox-exec)."
    if not binary():
        return False, "No encuentro OpenCode: brew install opencode"
    p = PROFILES.get("code")
    if not p or p.engine != "gguf":
        return False, "OpenCode necesita un modelo .gguf en [models.code] (kibo.toml)."
    if not Path(p.model).expanduser().is_file():  # not server.downloaded: ui imports this module
        return False, f"No encuentro el archivo {p.model} de {p.label}."
    return True, ""


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def parse(text: str) -> str | None:
    """The task without the «pídele a OpenCode que» part; None when the message is not for OpenCode."""
    text = router._fix_typos(text)
    for rx in (_VOCATIVE, *_EXPLICIT):
        if m := rx.match(text):
            rest = " ".join(x for x in (m.groupdict().get("mid"), text[m.end():]) if x).strip(" ,:")
            return _capital(re.sub(r"^esto\b[\s,:]*", "", rest, flags=re.I)) or text
    m = _ANY.search(text)
    if not m or _QUESTION.match(text):
        return None
    if _WITH.match(m.group(0)) and (not _ORDER.match(text) or _COMPARES.search(text)):
        return None
    if re.fullmatch(r"\W*((oye\s+)?kibo\W*)?", text[:m.start()], re.I):  # «que lo haga opencode: …»
        return _capital(text[m.end():].strip(" ,:.")) or text
    return text


# ---------- the locked copy ----------

def sandbox_profile(w: Path, home: Path, model_port: int, own_port: int) -> str:
    """Only two local ports, writes only in the copy and its HOME/TMPDIR, nothing of the owner's readable."""
    sub = lambda *paths: " ".join(f"(subpath {sb_path(p)})" for p in paths)  # noqa: E731
    own = f'(local ip "localhost:{own_port}")'
    return "\n".join([
        "(version 1)", "(allow default)", "(deny network*)",
        f"(allow network-bind {own})", f"(allow network-inbound {own})",
        f'(allow network-outbound (remote ip "localhost:{model_port}") (remote ip "localhost:{own_port}"))',
        "(deny file-write*)",
        f'(allow file-write* {sub(w / "obra", w / "home", w / "tmp")} (subpath "/dev"))',
        f"(deny file-read* {sub(home, '/Volumes', '/Users/Shared', '/private/tmp', '/private/var/folders')})",
        f"(allow file-read* {sub(home / '.local/bin', home / '.local/share/uv', home / '.opencode/bin', w)})",
        "(allow file-read-metadata)", "(deny signal)", "(allow signal (target same-sandbox))",
        "(deny lsopen)", "(deny appleevent-send)", "(deny job-creation)",
        "(deny user-preference-read)", "(deny user-preference-write)",  # cfprefsd would do it outside the cage
        '(deny process-exec (literal "/usr/bin/open") (literal "/usr/bin/osascript") (literal "/bin/launchctl") '
        '(literal "/usr/bin/security"))'])


def environment(w: Path, profile) -> dict[str, str]:
    """A clean environment: nothing of the owner's shell (keys, tokens) goes in."""
    obra = w / "obra"
    venv = next((obra / v for v in (".venv", "venv") if (obra / v / "bin").is_dir()), None)
    model = {"name": "local", "limit": {"context": profile.context, "output": 4096}}
    config = {
        "$schema": "https://opencode.ai/config.json",
        "provider": {"kibo": {"npm": "@ai-sdk/openai-compatible", "name": "Kibo",
                              "options": {"baseURL": f"http://127.0.0.1:{PORT}/v1", "timeout": 900000},
                              "models": {"local": model}}},
        "autoupdate": False, "share": "disabled",
        "permission": {"edit": "allow", "bash": "allow", "external_directory": "deny", "webfetch": "deny",
                       "websearch": "deny", "task": "deny"}}
    path = [str(venv / "bin")] if venv else []
    path += [str(Path(binary() or "opencode").parent), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
             "/usr/sbin", "/sbin"]
    env = {"PATH": ":".join(path), "HOME": str(w / "home"), "TMPDIR": str(w / "tmp"),
           "LANG": os.environ.get("LANG") or "en_US.UTF-8",
           "PYTHONPATH": ":".join(str(p) for p in (obra, obra / "src") if p == obra or p.is_dir()),
           "UV_OFFLINE": "1", "UV_NO_SYNC": "1", "OPENCODE_SERVER_PASSWORD": secrets.token_hex(16),
           "OPENCODE_CONFIG_CONTENT": json.dumps(config)}
    if venv:
        env["VIRTUAL_ENV"] = str(venv)
    return env


def kill_tree(roots: list[int]) -> None:
    """SIGKILL these processes, their groups and their descendants; nothing else."""
    # shortcut: a grandchild that left the group and lost its parent before this is not found; track them while
    # it runs if strays ever show up.
    kids: dict[int, list[int]] = {}
    for line in subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
        pid, ppid = map(int, line.split())
        kids.setdefault(ppid, []).append(pid)
    todo = list(roots)
    while todo:
        pid = todo.pop()
        todo += kids.get(pid, [])
        for kill in (os.killpg, os.kill):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                kill(pid, signal.SIGKILL)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_port(proc, port: int, seconds: float = 20) -> None:
    from . import ui
    end = time.time() + seconds
    while time.time() < end and proc.poll() is None:
        ui.check_cancel()
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
            return
        time.sleep(0.2)
    raise RuntimeError("OpenCode no ha arrancado")


def _follow(proc, events: Path, minutes: float, on_event) -> str:
    """Read the events as they arrive. "" or why it ended badly; TimeoutError past the time limit."""
    from . import server, ui
    end, touched, buf = time.time() + minutes * 60, time.time(), b""
    with open(events, "rb") as f:
        while True:
            done = proc.poll() is not None
            *lines, buf = (buf + f.read()).split(b"\n")
            for line in [*lines, buf] if done else lines:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict):
                    on_event(ev)
            if done:
                return "" if proc.returncode == 0 else f"OpenCode ha terminado con error {proc.returncode}"
            ui.check_cancel()
            if time.time() > end:
                raise TimeoutError(f"se ha agotado el tiempo ({minutes:g} min)")
            if time.time() - touched > 30:
                server.touch(busy=True)
                touched = time.time()
            time.sleep(0.3)


def run_opencode(w: Path, message: str, profile, minutes: float, on_event) -> str:
    port = _free_port()
    profile_file = w / "perfil.sb"  # outside what the sandbox can write, like the logs
    profile_file.write_text(sandbox_profile(w, Path.home().resolve(), PORT, port))
    base = ["sandbox-exec", "-f", str(profile_file), binary()]
    env = environment(w, profile)  # one for both: its password is how `run` gets into `serve`
    kw = {"cwd": w / "obra", "env": env, "stdin": subprocess.DEVNULL, "start_new_session": True}
    procs = []
    try:
        with open(w / "serve.log", "wb") as log, open(w / "eventos.jsonl", "wb") as out, open(w / "run.log",
                                                                                            "wb") as err:
            procs.append(subprocess.Popen([*base, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
                                          stdout=log, stderr=subprocess.STDOUT, **kw))
            _wait_port(procs[0], port)
            procs.append(subprocess.Popen([*base, "run", "--server", f"http://127.0.0.1:{port}", "--auto", "-m",
                                           "kibo/local", "--format", "json", message], stdout=out, stderr=err, **kw))
            return _follow(procs[1], w / "eventos.jsonl", minutes, on_event)
    finally:
        kill_tree([p.pid for p in procs])
        for p in procs:
            p.wait()


# ---------- copy in, differences out ----------

def _digest(p: Path) -> str:
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _copy(root: Path, obra: Path) -> dict[str, str] | None:
    """The folder's files (no secrets, no .git, no links) into obra: {path: sha256}, or None if it is too big."""
    from . import core, ui
    files = list(core.Workspace(root).walk(root, MAX_FILES))
    if len(files) >= MAX_FILES:
        ui.warn(f"La carpeta tiene {MAX_FILES} archivos o más: es demasiado grande para OpenCode. Abre una subcarpeta.")
        return None
    files = [p for p in files if not p.is_symlink() and p.is_file()]
    if sum(p.stat().st_size for p in files) > MAX_BYTES:
        ui.warn("La carpeta pesa más de 300 MB: es demasiado grande para OpenCode. Abre una subcarpeta.")
        return None
    manifest = {}
    for p in files:
        rel = p.relative_to(root).as_posix()
        dest = obra / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(p, dest)
        except OSError as exc:
            ui.warn(f"No puedo copiar {rel}: {exc}")
            continue
        manifest[rel] = _digest(dest)
    for name in CLONED:
        src = root / name
        if src.is_dir() and not src.is_symlink():  # APFS clone: instant, and the original stays untouched
            if subprocess.run(["cp", "-c", "-R", str(src), str(obra / name)], capture_output=True).returncode:
                shutil.rmtree(obra / name, ignore_errors=True)
    return manifest


def _junk(rel: str) -> bool:
    p = Path(rel)
    return (p.suffix in (".pyc", ".pyo") or p.name == ".coverage"
            or any(x == "__pycache__" or x.endswith(".egg-info") for x in p.parts))


def _ignored(root: Path, rels: list[str]) -> set[str]:
    """What the original folder's git ignores (nothing when it is not a repo)."""
    r = subprocess.run(["git", "-C", str(root), "check-ignore", "-z", "--stdin"], capture_output=True,
                       input="\0".join(rels).encode())
    return set(r.stdout.decode(errors="replace").split("\0")) if r.returncode == 0 else set()


def _differences(root: Path, obra: Path, manifest: dict[str, str]) -> list[tuple[str, bytes | None]] | None:
    """(path, new content or None to delete) worth proposing; None when there are too many."""
    from . import core, edits, ui
    found: dict[str, Path | None] = {}
    for p in core.Workspace(obra).walk(obra, 100_000):
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(obra):
            continue
        rel = p.relative_to(obra).as_posix()
        if manifest.get(rel) != _digest(p):
            found[rel] = p
    found.update({rel: None for rel in manifest if not os.path.lexists(obra / rel)})
    rels = [r for r in found if not _junk(r)]
    skip = _ignored(root, rels) if rels else set()
    if left := sorted(skip & set(rels)):
        ui.warn(f"OpenCode también tocó archivos que git ignora y no los propongo: {', '.join(left[:5])}"
                + (f" y {len(left) - 5} más" if len(left) > 5 else ""))
    out: list[tuple[str, bytes | None]] = []
    for rel in sorted(r for r in rels if r not in skip):
        orig = root / rel
        same = (not orig.is_symlink() and orig.is_file() and _digest(orig) == manifest[rel]
                if rel in manifest else not os.path.lexists(orig))
        p = found[rel]
        if not same:
            ui.warn(f"{rel} ha cambiado mientras OpenCode trabajaba: no lo toco.")
        elif p and p.stat().st_size > edits.MAX_WRITE:
            ui.warn(f"{rel}: demasiado grande para proponerlo.")
        else:
            out.append((rel, p.read_bytes() if p else None))
    if len(out) > MAX_CHANGES:
        ui.warn(f"OpenCode ha cambiado {len(out)} archivos (más de {MAX_CHANGES}): no propongo nada. Pídeme algo más "
                "acotado.")
        return None
    return out


# ---------- the turn ----------

class _Progress:
    """What OpenCode's events say: its last words, the commands it ran and the tokens."""

    def __init__(self, status):
        self.status, self.text, self.error, self.tokens = status, "", "", 0
        self.commands: list[tuple[str, bool]] = []

    def __call__(self, ev: dict) -> None:
        d = lambda x: x if isinstance(x, dict) else {}  # noqa: E731
        kind, part = ev.get("type"), d(ev.get("part"))
        if kind == "text" and str(part.get("text") or "").strip():
            self.text = str(part["text"]).strip()
        elif kind == "error":
            err = d(ev.get("error"))
            self.error = str(err.get("message") or d(err.get("data")).get("message") or "error")
        elif kind == "step_finish":
            self.tokens += sum(v for k, v in d(part.get("tokens")).items()
                               if k in ("input", "output") and isinstance(v, int))
        elif kind == "tool_use":
            tool, state = str(part.get("tool") or "?"), d(part.get("state"))
            inp = d(state.get("input"))
            if tool in ("shell", "bash"):  # its name in OpenCode 2 and before
                cmd = " ".join(str(inp.get("command") or "").split())[:120]
                meta = d(state.get("metadata"))
                code = d(meta.get("metadata")).get("exit", meta.get("exit"))
                self.commands.append((cmd, code == 0 if code is not None else state.get("status") == "completed"))
                msg = f"OpenCode ejecuta {cmd[:80]}"
            elif tool in ("read", "edit", "write"):
                name = Path(str(inp.get("path") or inp.get("filePath") or "")).name
                msg = f"OpenCode {'lee' if tool == 'read' else 'cambia'} {name}"
            else:
                msg = f"OpenCode usa {tool}"
            self.status.update(msg.replace("[", "(").replace("]", ")"))  # the terminal reads [..] as markup


def _fits(profile) -> bool:
    from . import memory, server, ui
    cur = server.current()
    if cur and cur.get("model") == profile.model:
        return True
    usable = memory.available_gb() + (cur["est_gb"] if cur else 0.0)
    need = profile.est_gb + SAFETY_GB
    if usable >= need:
        return True
    gb = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
    ui.warn(f"{profile.label} necesita {gb(need)} GB y hay {gb(usable)}: faltan {gb(need - usable)}. Cierra alguna "
            "app y pídemelo otra vez.")
    return False


def flow(task: str, session, *, runner=None) -> str | None:
    """One job for OpenCode on the open folder. runner: stand-in for run_opencode in the tests."""
    from . import agent, core, edits, server, ui
    ok, why = available()
    if not ok:
        ui.warn(why)
        return None
    profile = PROFILES["code"]
    if not _fits(profile):
        return None
    folder = session.folder
    root = folder.ws.root
    t0 = time.time()
    w = Path(tempfile.mkdtemp(prefix="kibo-obra-")).resolve()
    try:
        for d in ("obra", "home", "tmp"):
            (w / d).mkdir()
        with ui.thinking("Copiando la carpeta…"):
            manifest = _copy(root, w / "obra")
        if manifest is None:
            return None
        talk = f"\n\nConversación anterior:\n{session.transcript(3000)}" if session.follow_up(task) else ""
        message = f"Tarea: {task}{talk}\n\n{RULES}"
        try:
            with ui.thinking("OpenCode está en ello…") as st:
                server.ensure(profile)
                server.touch(busy=True)
                try:
                    seen = _Progress(st)
                    failed = (runner or run_opencode)(w, message, profile, MINUTES, seen)
                finally:
                    server.touch(busy=False)
        except Exception as exc:  # noqa: BLE001
            ui.error(f"OpenCode no ha podido: {exc}")
            return None
        if (failed or seen.error) and not seen.text:
            ui.error(f"OpenCode no ha podido: {seen.error or failed}")
            return None
        if failed or seen.error:
            ui.warn(f"OpenCode no ha terminado bien ({seen.error or failed}): mira con cuidado lo que propone.")
        changes = _differences(root, w / "obra", manifest)
    finally:
        shutil.rmtree(w, ignore_errors=True)  # our own mkdtemp
    if changes is None:
        return None
    staging = folder.staging
    staging.clear()
    staging.web = False
    for rel, data in changes:
        try:
            staging.delete(rel, literal=True) if data is None else staging.stage(rel, data, literal=True)
        except core.Refused as exc:
            ui.warn(str(exc))
    proposed = list(staging.changes)
    out = seen.text or "OpenCode no ha dejado resumen."
    if proposed:
        out = core.as_proposal(out)
    else:
        out += "\n\nNo hay cambios que proponer."
    results = [(cmd, "bien" if good else "falló") for cmd, good in seen.commands]
    if results:  # Kibo's own record of what ran, not the model's word
        out += "\n\nComprobado:\n" + "\n".join(f"- `{cmd}` → {res}" for cmd, res in results[-3:])
    n = len(results)
    ui.answer(out, "opencode", time.time() - t0, trace=[f"$ {cmd} → {res}" for cmd, res in results],
              extra=f"{n} comando{'s' if n != 1 else ''} · {seen.tokens / 1000:.1f}k tokens en local", keep_paths=True)
    written = edits.review(staging)
    if written:
        ui.changes(written)
    if proposed:
        folder.last_written = [d[1:] for d in written]
    folder.note = core.outcome_note(written, [r for r in proposed if r not in {d[1:] for d in written}], str(root))
    session.core_msgs = None
    name = folder.label or root.name
    agent.log(f"[core:{name}] {task}", f"OpenCode worked on a copy ({profile.name})"
              + (f"; wrote {', '.join(written)} with the owner's yes" if written else ""), ["opencode"])
    return out
