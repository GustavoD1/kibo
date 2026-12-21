"""Photos understood on this Mac: the configured Qwen3.5 served by mlx_vlm.server, one image turn at a time."""

from __future__ import annotations

import dataclasses
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import agent, delegate, lang, memory, npu, router, server, ui, web
from .config import PROFILES, SAFETY_GB, Profile

VISION_EXTRA_GB = 1.6  # image peak minus text peak, Qwen3.5-9B at 1024×768: 7.1 − 5.5 GB (2026-12-04)
MAX_SIDE = 1024        # longest side sent to the model: bounds memory and time


def pick_profile() -> tuple[Profile, str]:
    """The largest configured Qwen3.5 that fits in free RAM with an image, else the smallest with a note."""
    found = sorted((p for p in PROFILES.values() if p.engine == "mlx" and "qwen3.5" in p.model.lower()), key=lambda p: -p.est_gb)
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


FOLLOW_INSTRUCTIONS = """The user sent a photo and asked about it. Classify their next message with one word.
ASK: a question or request for more information about what is in the photo (what, which, how much, how, why, \
when, where, describe, translate, explain).
DO: an order to save, store, note, write down, add, create, send, email or edit something.
CHAT: thanks, ok, yes, no, or any other acknowledgement.
NEW: a question about something else that is not in the photo (the user's notes, calendar, projects, the news).
Examples:
Previous: ¿qué planta es esta? New: ¿cada cuánto se riega? -> ASK
Previous: ¿qué pone en el cartel? New: tradúcelo al inglés -> ASK
Previous: ¿qué ves? New: dime más -> ASK
Previous: ¿qué es esto? New: guarda esto en una nota -> DO
Previous: ¿qué pone? New: mándaselo a Luis -> DO
Previous: ¿de qué color es? New: gracias -> CHAT
Previous: ¿qué es? New: perfecto -> CHAT
Previous: what car is this? New: how much does it cost? -> ASK
Previous: what is this dish? New: what's on my calendar tomorrow? -> NEW
Reply with one word: ASK, DO, CHAT or NEW."""


def stays_on_photo(text: str, session: agent.Session) -> bool:
    """Does this message still ask about the chat's last photo? Then the vision server answers it again.
    Actions (save, note, send…) and new topics go the text way, which has the tools. The Apple model reads the
    sentence (33/34 on a held-out Spanish/English set, 2026-12-05); without it, the follow-up words decide."""
    if not session.images or text.startswith("/") or router.route(text).skill != "query-vault":
        return False
    if npu.available():
        prev = session.turns[-1][0] if session.turns else ""
        try:
            out = npu.ask(f"Previous: {prev[:300]} New: {text.strip()[:600]} ->", FOLLOW_INSTRUCTIONS, timeout=10)
            return out.strip().upper().startswith("ASK")
        except Exception:  # noqa: BLE001
            pass
    return session.follow_up(text)


def answer(text: str, images: list[Path], session: agent.Session) -> str | None:
    with delegate.private(session.private):
        return _answer(text, images, session)


def _answer(text: str, images: list[Path], session: agent.Session) -> str | None:
    """One turn about photos: no tools, no file changes; chat history plus notes and web as text."""
    from pydantic_ai import BinaryContent
    t0 = time.time()
    try:
        profile, note = pick_profile()
    except RuntimeError as exc:
        ui.error(str(exc))
        return None
    if note:
        ui.info(note)
    trace = ["foto · sin herramientas"]
    ctx = None
    why = router.wants_web(text) if delegate.web_enabled() else ""
    if delegate.private_chat and router.wants_web(text):
        ui.info(delegate.NO_WEB)
    if why:
        with ui.thinking("Buscando en internet…"):
            q0, a0 = session.turns[-1] if session.turns else ("", "")
            ctx = web.context(text, q0, session.follow_up(text), a0)
        trace.append(f"internet ({why})" if ctx else f"internet falló: {web.last_error}")
    follow = session.follow_up(text)  # the subject is the photo and the earlier turns, not the notes
    prompt = (text if follow else agent.with_notes(text)) + ("\n\n" + ctx.block if ctx else "") + lang.hint()
    cur = server.current() or {}
    loaded = cur.get("model") == profile.model and cur.get("kind") == "vision"
    label = profile.label or profile.name
    busy = "Mirando la foto…" if loaded else f"Cargando {label} para ver la foto…"
    try:
        with server.model_lock(), ui.thinking(busy) as st, tempfile.TemporaryDirectory() as tmp:
            # each image is read right after it is prepared, so same-named files never overwrite each other
            parts = [BinaryContent(data=prepare(Path(p), Path(tmp)).read_bytes(), media_type="image/jpeg")
                     for p in images]
            server.ensure(profile, vision=True)
            st.update("Mirando la foto…")
            try:
                server.touch(busy=True)  # inside the try: a Stop right after it must still clear busy
                result = agent._agent(profile, "query-vault", False, tools=[]).run_sync(
                    [prompt, *parts], message_history=session.messages() or None)
            finally:
                server.touch(busy=False)
    except Exception as exc:  # noqa: BLE001
        ui.error(f"No he podido mirar la foto: {str(exc).splitlines()[0][:200]}")
        return None
    out, _ = web.keep_real_links(result.output, web.seen_text(result.all_messages()))
    ui.answer(out, profile.name, time.time() - t0, trace=trace, bad=agent.bad_links(out),
              urls=ctx.urls if ctx else None, extra="🖼️ foto")
    session.remember(text, out)
    session.images = [str(p) for p in images]
    session.last_web = bool(ctx)
    # shortcut: image turns stay out of the finetune dataset (trajectory); add them when finetune learns images
    agent.log(text, f"Answered about {len(images)} image(s) locally ({profile.name})", ["vision"])
    return out
