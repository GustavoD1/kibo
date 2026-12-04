"""Runner: one turn at a time in a worker thread; everything the engine prints becomes events."""

from __future__ import annotations

import ctypes
import io
import logging
import os
import signal
import subprocess
import tempfile
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from .. import agent, core, server, ui
from . import chats
from .sink import AppSink

log = logging.getLogger(__name__)
TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".yaml", ".yml", ".toml", ".xml", ".log"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp"}
TEXT_EVENTS = {"info", "ok", "warn", "error", "say"}


class Busy(Exception):
    """A turn or a recording is already running."""


class Runner:
    # shortcut: la generación ya pedida al servidor del modelo sigue hasta acabar (no hay cancelación en
    # mlx_lm.server); el siguiente turno espera al lock. Mejorar con streaming y cierre de la conexión si molesta.
    def __init__(self, emit: Callable[[dict], None]):
        self._emit = emit
        self._events: list[dict] = []
        self.sink = AppSink(self._record)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._sessions: dict[str, tuple[agent.Session, object]] = {}

    def _record(self, ev: dict) -> None:
        self._events.append(ev)
        self._emit(ev)

    def answer(self, qid: str, value: str) -> bool:
        return self.sink.answer_question(qid, value)

    def settings(self, model: str | None = None, speak: bool | None = None, details: bool | None = None) -> dict:
        if model is not None:
            if model not in ui.MODELS:
                raise ValueError(f"modelo desconocido: {model!r}")
            ui.set_model(model)
        if speak is not None:
            ui.settings["speak"] = speak
        if details is not None:
            ui.settings["details"] = details
        return dict(ui.settings)

    def _start(self, target, *args) -> str:
        tid = uuid.uuid4().hex[:8]
        with self._lock:
            if self._thread is not None:
                raise Busy("Kibo está ocupado con otro turno")
            self._thread = threading.Thread(target=self._worker, args=(tid, target, *args), daemon=True)
            self._thread.start()
        return tid

    def submit(self, chat_id: str, text: str, files: list[str]) -> str:
        chat = chats.load(chat_id)
        with self._lock:  # fail with Busy before touching the saved chat
            if self._thread is not None:
                raise Busy("Kibo está ocupado con otro turno")
        chat.messages.append({"role": "user", "text": text, "files": files, "meta": {}})
        chats.save(chat)
        return self._start(self._turn, chat, text, files)

    def voice(self, chat_id: str) -> str:
        return self._start(self._listen)

    def _worker(self, tid, target, *args) -> None:
        prev, stopped = ui._sink, False
        self._events = []
        self.sink.begin(tid)
        ui.set_sink(self.sink)
        try:
            target(tid, *args)
        except KeyboardInterrupt:
            stopped = True
        except Exception as exc:  # noqa: BLE001
            log.exception("turn failed")
            ui.error(f"Algo falló: {exc}")
        finally:
            ui.set_sink(prev)
            with self._lock:
                self._thread = None  # free before `done`, so the client may submit right after it
            self._emit({"type": "done", "turn": tid, "stopped": stopped or self.sink._cancelled})

    def _listen(self, tid: str) -> None:
        from .. import voice
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "voz.wav"
            voice.record(wav, out=io.StringIO())
            self.sink.check_cancel()  # record() may swallow the interrupt
            text = voice.transcribe(wav)
        self._emit({"type": "voice_text", "turn": tid, "text": text})

    def _attachments(self, chat_id: str, files: list[str]) -> str:
        out = []
        for name in files:
            path, ext = chats.ROOT / "files" / chat_id / name, Path(name).suffix.lower()
            try:
                if ext in IMAGE_TYPES:
                    ui.warn("Las fotos llegan en la próxima versión")
                    continue
                if ext in TEXT_TYPES:
                    body = path.read_text(encoding="utf-8", errors="replace")
                elif ext in core.DOC_TYPES:
                    body = "\n".join(core.doc_lines(path))
                else:
                    ui.warn(f"No sé leer el adjunto {name}")
                    continue
            except Exception as exc:  # noqa: BLE001
                ui.warn(f"No pude leer el adjunto {name}: {exc}")
                continue
            out.append(f"\n\n[Adjunto: {name}]\n{body[:core.DOC_CHARS]}")
        return "".join(out)

    def _session(self, chat):
        if chat.id in self._sessions:
            return self._sessions[chat.id]
        folder = None
        if chat.mode == "core" and chat.folder:
            ws = core.open_folder(chat.folder)
            folder = core.Folder(ws, ws.overview())
        self._sessions[chat.id] = (agent.Session(turns=[tuple(t) for t in chat.turns]), folder)
        return self._sessions[chat.id]

    def _turn(self, tid: str, chat, text: str, files: list[str]) -> None:
        from .. import __main__ as main
        try:
            session, folder = self._session(chat)
        except SystemExit as exc:
            ui.error(str(exc))
            return
        try:
            self._sessions[chat.id] = (main.run_line(text + self._attachments(chat.id, files), session, folder), folder)
        finally:  # a stopped turn keeps what it produced
            session = self._sessions[chat.id][0]
            ev = self._events
            answers = [e for e in ev if e["type"] == "answer"]
            reply = answers[-1]["text"] if answers else "\n".join(
                e["text"] if e["type"] in TEXT_EVENTS else e["body"] for e in ev if e["type"] in TEXT_EVENTS | {"panel"})
            chat.messages.append({"role": "kibo", "text": reply, "files": [], "meta": answers[-1] if answers else {}})
            chat.turns = [list(t) for t in session.turns]
            chats.save(chat)
        if answers and ui.settings.get("speak"):
            from .. import voice
            voice.speak(reply)

    def stop(self) -> None:
        with self._lock:
            t = self._thread
            if t is None:
                return
            self.sink.cancel()
            if t.is_alive():
                ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(t.ident), ctypes.py_object(KeyboardInterrupt))
        keep = {p for p in ((server.current() or {}).get(k) for k in ("pid", "watchdog")) if p}
        kids = subprocess.run(["pgrep", "-P", str(os.getpid())], capture_output=True, text=True).stdout.split()
        for pid in (int(p) for p in kids if int(p) not in keep):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        from .. import __main__ as main
        main._stop_voice()
