"""Start, reuse or switch the local mlx_lm.server so only one model is loaded at a time."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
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


def _ready() -> bool:
    try:
        urllib.request.urlopen(BASE_URL + "/models", timeout=2)
        return True
    except Exception:
        return False


_lock_guard = threading.Lock()
_lock_depth = 0
_lock_file = None


@contextlib.contextmanager
def model_lock():
    """One user of the model across processes (flock); reentrant inside this process."""
    global _lock_depth, _lock_file
    with _lock_guard:
        if _lock_depth == 0:
            STATE_DIR.mkdir(exist_ok=True)
            f = open(STATE_DIR / "model.lock", "w")
            try:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    ui.info("Otro Kibo está usando el modelo; espero a que termine…")
                    fcntl.flock(f, fcntl.LOCK_EX)
            except BaseException:
                f.close()
                raise
            _lock_file = f
        _lock_depth += 1
    try:
        yield
    finally:
        with _lock_guard:
            _lock_depth -= 1
            if _lock_depth == 0:
                _lock_file.close()  # closing releases the flock
                _lock_file = None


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


def watchdog() -> None:
    """Runs detached: stops the server once it has been idle longer than its profile allows."""
    from .config import IDLE_MINUTES
    while True:
        time.sleep(30)
        cur = current()
        if not cur:
            return
        if cur.get("busy"):
            continue  # never unload in the middle of a request
        idle = time.time() - cur.get("last_used", cur.get("started", time.time()))
        if idle > IDLE_MINUTES.get(cur["profile"], 10) * 60:
            stop()
            return


def ensure(profile: Profile, timeout: float = 300) -> None:
    """Make sure the server is up with this profile's model, restarting it to free the old one."""
    cur = current()
    if cur and cur["model"] == profile.model and _ready():
        return
    stop()
    STATE_DIR.mkdir(exist_ok=True)
    proc = subprocess.Popen(
        [str(PYTHON), "-m", "mlx_lm", "server", "--model", profile.model, "--host", HOST, "--port", str(PORT),
         # Bounded KV prompt cache: unbounded, it grew to ~4 GB and crashed the foco model (Metal OOM).
         "--prompt-cache-size", "2", "--prompt-cache-bytes", str(1 << 30),
         "--decode-concurrency", "1", "--prompt-concurrency", "1",
         # 8-bit KV cache past 2K tokens (about half the context memory) where the model supports it.
         *(["--kv-bits", str(profile.kv_bits), "--quantized-kv-start", "2048"] if profile.kv_bits else [])],
        stdout=open(LOG, "a"), stderr=subprocess.STDOUT, start_new_session=True,
    )
    now = time.time()
    dog = subprocess.Popen([str(PYTHON), "-c", "from kibo.server import watchdog; watchdog()"],
                           cwd=str(STATE_DIR.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           start_new_session=True)
    STATE.write_text(json.dumps({"pid": proc.pid, "model": profile.model, "profile": profile.name,
                                 "est_gb": profile.est_gb, "started": now, "last_used": now,
                                 "owner": os.getpid(), "watchdog": dog.pid}))
    start = time.time()
    while time.time() - start < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"mlx_lm.server exited; see {LOG}")
        if _ready():
            return
        time.sleep(0.5)
    raise TimeoutError("mlx_lm.server did not start in time")
