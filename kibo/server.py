"""Start, reuse or switch the local mlx_lm.server so only one model is loaded at a time."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
import urllib.request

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


def stop() -> None:
    cur = current()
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
    STATE.write_text(json.dumps({"pid": proc.pid, "model": profile.model, "profile": profile.name,
                                 "est_gb": profile.est_gb, "started": now, "last_used": now}))
    subprocess.Popen([str(PYTHON), "-c", "from kibo.server import watchdog; watchdog()"],
                     cwd=str(STATE_DIR.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    start = time.time()
    while time.time() - start < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"mlx_lm.server exited; see {LOG}")
        if _ready():
            return
        time.sleep(0.5)
    raise TimeoutError("mlx_lm.server did not start in time")
