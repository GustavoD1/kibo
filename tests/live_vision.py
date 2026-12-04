"""Live check of photo turns with the real Qwen3.5 through mlx_vlm.server. Nothing is written to the vault.

    uv run python tests/live_vision.py

For each configured Qwen3.5 whose weights are already downloaded (nothing is downloaded), it asks about a red
square and prints the time and the memory peak. The peak is the drop in free RAM from a stopped server, which
also counts Metal buffers that the process RSS misses. Then it checks that a text turn swaps back to mlx_lm.server.
Prints PASS/FAIL per step and exits non-zero on any failure.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")


def cached(repo: str) -> bool:
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    return (hub / ("models--" + repo.replace("/", "--"))).exists()


def main() -> int:
    from PIL import Image, ImageDraw

    from kibo import agent, memory, server, vision
    from kibo.config import PROFILES

    agent.log = lambda *a, **k: None  # keep the owner's action log clean
    fails = 0

    def check(ok: bool, what: str) -> None:
        nonlocal fails
        fails += not ok
        print(("PASS " if ok else "FAIL ") + what, flush=True)

    tmp = Path(tempfile.mkdtemp())
    img = Image.new("RGB", (1600, 1200), "white")
    ImageDraw.Draw(img).rectangle((500, 350, 1100, 850), fill="red")
    img.save(tmp / "cuadrado.png")

    qwens = [p for p in PROFILES.values() if "qwen3.5" in p.model.lower()]
    extra = "mlx-community/Qwen3.5-4B-4bit"
    if all(p.model != extra for p in qwens):
        from kibo.config import Profile
        qwens.append(Profile("ligero", extra, 4.2, 8192, "", kv_bits=8, label="Qwen3.5 4B"))
    for base in qwens:
        if not cached(base.model):
            print(f"SKIP {base.label}: not downloaded")
            continue
        server.stop()
        time.sleep(2)
        free0, low, stop = memory.available_gb(), [memory.available_gb()], threading.Event()

        def sample() -> None:
            while not stop.is_set():
                low[0] = min(low[0], memory.available_gb())
                time.sleep(0.2)
        prof = vision.dataclasses.replace(base, est_gb=base.est_gb + vision.VISION_EXTRA_GB)
        vision.pick_profile = lambda prof=prof: (prof, "")
        th = threading.Thread(target=sample, daemon=True)
        th.start()
        t = time.time()
        out = vision.answer("¿De qué color es el cuadrado? Responde con una palabra.", [tmp / "cuadrado.png"],
                            agent.Session()) or ""
        secs = time.time() - t
        stop.set()
        th.join()
        peak = free0 - low[0]
        print(f"     {base.label}: {secs:.1f} s (with load), peak {peak:.1f} GB, answer {out.strip()[:60]!r}")
        check("rojo" in out.lower(), f"{base.label} sees the red square")
        check((server.current() or {}).get("kind") == "vision", f"{base.label} served by mlx_vlm.server")
        t = time.time()
        out2 = vision.answer("¿Y de qué color es el fondo? Una palabra.", [tmp / "cuadrado.png"], agent.Session()) or ""
        print(f"     follow-up with the server loaded: {time.time() - t:.1f} s, answer {out2.strip()[:60]!r}")
        check("blanc" in out2.lower(), f"{base.label} answers a second question without reloading")

    pid = (server.current() or {}).get("pid")
    server.ensure(PROFILES["diario"])
    cur = server.current() or {}
    check(cur.get("kind") == "text" and cur.get("pid") != pid, "a text turn swaps back to mlx_lm.server")
    server.stop()
    print("ALL PASS" if not fails else f"{fails} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
