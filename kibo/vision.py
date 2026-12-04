"""Photos understood on this Mac: the configured Qwen3.5 served by mlx_vlm.server, one image turn at a time."""

from __future__ import annotations

import dataclasses
import re
import subprocess
from pathlib import Path

from . import memory, server
from .config import PROFILES, SAFETY_GB, Profile

VISION_EXTRA_GB = 1.6  # image peak minus text peak, Qwen3.5-9B at 1024×768: 7.1 − 5.5 GB (2026-12-04)
MAX_SIDE = 1024        # longest side sent to the model: bounds memory and time


def pick_profile() -> tuple[Profile, str]:
    """The largest configured Qwen3.5 that fits in free RAM with an image, else the smallest with a note."""
    found = sorted((p for p in PROFILES.values() if "qwen3.5" in p.model.lower()), key=lambda p: -p.est_gb)
    if not found:
        raise RuntimeError("No tengo configurado un modelo Qwen3.5 para entender fotos.")
    cands = [dataclasses.replace(p, est_gb=p.est_gb + VISION_EXTRA_GB) for p in found]
    cur = server.current()
    usable = memory.available_gb() + (cur["est_gb"] if cur else 0.0)  # a loaded model is freed on switch
    for p in cands:
        if usable >= p.est_gb + SAFETY_GB:
            return p, ""
    small = cands[-1]
    return small, f"RAM libre {usable:.1f} GB: uso {small.label} para la foto; puede ir lento."


def _size(src: Path) -> tuple[int, int] | None:
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src)],
                         capture_output=True, text=True).stdout
    w, h = re.search(r"pixelWidth: (\d+)", out), re.search(r"pixelHeight: (\d+)", out)
    return (int(w.group(1)), int(h.group(1))) if w and h else None


def prepare(src: Path, out_dir: Path) -> Path:
    """A JPEG copy of the image in out_dir, at most MAX_SIDE on its longest side (HEIC included)."""
    # shortcut: sips is macOS-only, like the rest of Kibo; use Pillow + pillow-heif if Kibo runs elsewhere
    size = _size(src)
    if not size:
        raise ValueError(f"No pude abrir la imagen {src.name}")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{src.stem}.jpg"
    shrink = ["-Z", str(MAX_SIDE)] if max(size) > MAX_SIDE else []
    done = subprocess.run(["sips", *shrink, "-s", "format", "jpeg", str(src), "--out", str(out)],
                          capture_output=True)
    if done.returncode or not out.exists():
        raise ValueError(f"No pude abrir la imagen {src.name}")
    return out
