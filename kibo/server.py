"""Start, reuse or switch the local model server (mlx_lm, or mlx_vlm for images) so only one model is loaded at a time."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.request

from . import ui
from .config import BASE_URL, HOST, PORT, PYTHON, STATE_DIR, Profile

STATE = STATE_DIR / "server.json"
LOG = STATE_DIR / "server.log"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def current() -> dict | None:
    """The running server started by Kibo: {'pid', 'model', 'profile', 'est_gb'} or None."""
    if not STATE.exists():
        return None
    data = json.loads(STATE.read_text())
    return data if _alive(data.get("pid", -1)) else None


def downloaded(model: str) -> bool:
    """The model's files are on this Mac (models load offline: one that is not here cannot start)."""
    from pathlib import Path

    if model.endswith(".gguf"):
        return Path(model).expanduser().is_file()
    from huggingface_hub import try_to_load_from_cache
    return Path(model).expanduser().is_dir() or isinstance(try_to_load_from_cache(model, "config.json"), str)


def _ready(gguf: bool = False) -> bool:
    try:  # llama-server answers 503 on /health while it loads
        urllib.request.urlopen(f"http://{HOST}:{PORT}/health" if gguf else BASE_URL + "/models", timeout=2)
        return True
    except Exception:
        return False


def _llama_server() -> str:
    found = shutil.which("llama-server") or next(
        (p for p in ("/opt/homebrew/bin/llama-server", "/usr/local/bin/llama-server") if os.path.exists(p)), None)
    if not found:
        raise RuntimeError("falta llama-server: brew install llama.cpp")
    return found


_lock_guard = threading.Lock()
_lock_holders: list[object] = []  # one token per open model_lock() in this process
_lock_file = None
_starting = threading.Lock()  # one start at a time in this process


@contextlib.contextmanager
def model_lock(wait: bool = True):
    """One user of the model across processes (flock); reentrant inside this process. wait=False raises
    BlockingIOError when another Kibo has it.
    Waits in short polls so the app's Stop (ui.check_cancel) and Ctrl+C both get through."""
    # Per-process reentrancy is safe only because the app's Runner runs one turn at a time.
    global _lock_file
    me = object()
    try:  # the token is added inside the try and removed only if present: an async interrupt can't unpair them
        with _lock_guard:
            _lock_holders.append(me)
            if _lock_file is None:
                STATE_DIR.mkdir(exist_ok=True)
                _lock_file = open(STATE_DIR / "model.lock", "w")
                said = False
                while True:
                    try:
                        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if not wait:
                            raise
                        if not said:
                            ui.info("Otro Kibo está usando el modelo; espero a que termine…")
                            said = True
                        ui.check_cancel()
                        time.sleep(0.2)
        yield
    finally:
        with _lock_guard:
            if me in _lock_holders:
                _lock_holders.remove(me)
            if not _lock_holders and _lock_file is not None:
                _lock_file.close()  # closing releases the flock
                _lock_file = None


def stop_mine_if_idle() -> None:
    """Stop the server this process started, unless some Kibo holds the model lock (then the watchdog will)."""
    # flock is per open file, so our own model_lock would look busy below. The guard is held while waiting for
    # another Kibo, so outside it a set _lock_file means we really hold the lock. A timeout, not a block: a
    # cancelled wait leaves within 0.2 s; if the guard stays busy, fall through to the flock test.
    if _lock_guard.acquire(timeout=1):
        try:
            mine = _lock_file is not None
        finally:
            _lock_guard.release()
        if mine:
            stop(only_mine=True)
            return
    STATE_DIR.mkdir(exist_ok=True)
    with open(STATE_DIR / "model.lock", "w") as f:  # closing releases the flock
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        stop(only_mine=True)  # while holding the lock, so no other Kibo starts using it meanwhile


def stop_if_free() -> bool:
    """`kibo --parar`: stop the model unless another Kibo is answering with it (holds the model lock)."""
    STATE_DIR.mkdir(exist_ok=True)
    with open(STATE_DIR / "model.lock", "w") as f:  # closing releases the flock
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        stop()  # while holding the lock, so no other Kibo starts using it meanwhile
        return True


def stop(only_mine: bool = False) -> None:
    cur = current()
    if only_mine and (cur or {}).get("owner") != os.getpid():
        return
    if cur:
        os.kill(cur["pid"], signal.SIGTERM)
        for _ in range(50):
            if not _alive(cur["pid"]):
                break
            time.sleep(0.2)
    STATE.unlink(missing_ok=True)


def touch(busy: bool = False) -> None:
    """Record the last request time and whether a request is running (read by the idle watchdog)."""
    cur = current()
    if cur:
        cur["last_used"] = time.time()
        cur["busy"] = busy
        STATE.write_text(json.dumps(cur))


def watchdog(pid: int | None = None) -> None:
    """Runs detached: stops the server once it has been idle longer than its profile allows.
    Exits when its server `pid` was replaced: the new server has its own watchdog."""
    from .config import IDLE_MINUTES
    while True:
        time.sleep(30)
        cur = current()
        if not cur or (pid is not None and cur.get("pid") != pid):
            return
        if cur.get("busy"):
            continue  # never unload in the middle of a request
        idle = time.time() - cur.get("last_used", cur.get("started", time.time()))
        if idle > IDLE_MINUTES.get(cur["profile"], 10) * 60:
            stop()
            return


def ensure(profile: Profile, timeout: float = 300, vision: bool = False, early: bool = False) -> None:
    """Make sure the server is up with this profile's model, restarting it to free the old one.
    vision=True serves the same model with mlx_vlm.server (image turns) on the same port: never two models.
    early=True (agent.warm) never takes out another model: a turn may be using it."""
    while not _starting.acquire(blocking=not early, timeout=-1 if early else 0.2):
        if early:
            raise RuntimeError("otro turno ya está cargando el modelo")
        ui.check_cancel()  # agent.warm() is already loading it: wait for that one
    try:
        cur = current() if early else None
        if cur and (cur["model"] != profile.model or cur.get("kind", "text") != "text"):
            raise RuntimeError("ya hay otro modelo cargado")
        _ensure(profile, timeout, vision)
    finally:
        _starting.release()


def _ensure(profile: Profile, timeout: float, vision: bool) -> None:
    kind = "vision" if vision else "text"
    gguf = profile.engine == "gguf"
    if vision and gguf:  # before stopping the model that is loaded
        raise RuntimeError(f"{profile.label} no puede ver fotos: hace falta un modelo de MLX")
    name = "llama-server" if gguf else "mlx_vlm.server" if vision else "mlx_lm.server"
    probe = (True,) if gguf else ()
    cur = current()
    if cur and cur["model"] == profile.model and cur.get("kind", "text") == kind and _ready(*probe):
        return
    binary = _llama_server() if gguf else ""  # before stopping the model that is loaded
    stop()
    STATE_DIR.mkdir(exist_ok=True)
    # 8-bit KV cache past 2K tokens, for photos only: with it mlx_lm.server stops keeping the instructions it already
    # read, so every answer started 0.45 s later instead of 0.13-0.27, and it saved nothing (12K tokens: 8.3 GB at
    # the peak with it, 7.8 without; Qwen3.5 9B, 2026-12-22).
    kv = ["--kv-bits", str(profile.kv_bits), "--quantized-kv-start", "2048"] if profile.kv_bits else []
    if gguf:
        argv = [binary, "-m", os.path.expanduser(profile.model), "--host", HOST, "--port", str(PORT),
                "-c", str(profile.context), "-ngl", "99", "--jinja", "-np", "1", "-fa", "on",
                "-ctk", "q8_0", "-ctv", "q8_0", "--cache-ram", "2048"]  # MB of chats already read; its default is 8 GB
    elif vision:
        argv = [str(PYTHON), "-m", "mlx_vlm.server", "--model", profile.model, "--host", HOST, "--port", str(PORT),
                *kv]
    else:
        argv = [str(PYTHON), "-m", "mlx_lm", "server", "--model", profile.model, "--host", HOST, "--port", str(PORT),
                # Bounded KV prompt cache: unbounded, it grew to ~4 GB and crashed the foco model (Metal OOM).
                "--prompt-cache-size", "6", "--prompt-cache-bytes", str(1 << 30),
                "--decode-concurrency", "1", "--prompt-concurrency", "1"]
    proc = subprocess.Popen(argv, stdout=open(LOG, "a"), stderr=subprocess.STDOUT, start_new_session=True)
    now = time.time()
    dog = subprocess.Popen([str(PYTHON), "-c", f"from kibo.server import watchdog; watchdog({proc.pid})"],
                           cwd=str(STATE_DIR.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           start_new_session=True)
    STATE.write_text(json.dumps({"pid": proc.pid, "model": profile.model, "profile": profile.name,
                                 "est_gb": profile.est_gb, "kind": kind, "started": now, "last_used": now,
                                 "owner": os.getpid(), "watchdog": dog.pid}))
    start = time.time()
    while time.time() - start < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"{name} exited; see {LOG}")
        if _ready(*probe):
            return
        time.sleep(0.5)
    raise TimeoutError(f"{name} did not start in time")
