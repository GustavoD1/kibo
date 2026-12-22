"""Runner: one turn at a time in a worker thread; everything the engine prints becomes events."""

from __future__ import annotations

import ctypes
import io
import logging
import os
import signal
import subprocess
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from .. import agent, core, server, ui
from ..config import PROFILES
from ..router import DEFAULT_SKILL, Route
from . import chats
from .sink import AppSink

log = logging.getLogger(__name__)
TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".yaml", ".yml", ".toml", ".xml", ".log"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp"}
TEXT_EVENTS = {"info", "ok", "warn", "error", "say"}


class Busy(Exception):
    """A turn or a recording is already running."""


def _speak(text: str) -> None:
    """Piper takes a second or two: never on the request or the turn's thread."""
    from .. import voice
    threading.Thread(target=voice.speak, args=(text,), daemon=True).start()


class Runner:
    # shortcut: mlx_lm.server no cancela una generación, así que Parar apaga el servidor si está respondiendo
    # (el siguiente mensaje lo vuelve a cargar). Mejorar con streaming y cierre de la conexión si la espera molesta.
    def __init__(self, emit: Callable[[dict], None]):
        self._emit = emit
        self._events: list[dict] = []
        self.sink = AppSink(self._record)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._running: dict | None = None  # {id, chat} of the turn in _thread, for clients that load mid-turn
        self._interruptible = False
        self._sessions: dict[str, tuple[agent.Session, object]] = {}
        self._finish = threading.Event()
        self._partial = ""  # the answer being written: what Parar leaves in the chat
        self._warming: threading.Thread | None = None
        self._read: tuple = ()  # (server's pid, folder) whose instructions the model has already read
        self._reading: tuple[str, int] | None = None  # the answer the speaker icon is reading

    def _record(self, ev: dict) -> None:
        if ev["type"] == "partial":
            self._partial = ev["text"]
        else:
            if ev["type"] == "answer":
                self._partial = ""
            self._events.append(ev)
        self._emit(ev)

    def answer(self, qid: str, value: str) -> bool:
        return self.sink.answer_question(qid, value)

    def settings(self, model: str | None = None, speak: bool | None = None, details: bool | None = None) -> dict:
        if model is not None:
            if model not in ui.MODELS:
                raise ValueError(f"modelo desconocido: {model!r}")
            ui.settings["model"] = model  # set_model would print ok(), which could land in a running turn
        if speak is not None:
            from .. import voice
            ui.settings["speak"] = speak
            if not speak:
                voice.stop_speaking()  # off cuts it now
        if details is not None:
            ui.settings["details"] = details
        return dict(ui.settings)

    def read_aloud(self, chat_id: str, index: int | None) -> bool:
        """The speaker icon under one of Kibo's answers (2026-12-06: any answer, not only the last). Pressing it
        again while that answer is being read stops it; None just stops. True when it starts reading."""
        from .. import voice
        msgs = chats.load(chat_id).messages
        if index is not None and not (0 <= index < len(msgs) and msgs[index].get("role") == "kibo"):
            raise ValueError("Ese mensaje no es una respuesta de Kibo")
        again = self._reading == (chat_id, index) and voice.busy()
        voice.stop_speaking()
        self._reading = None
        if index is None or again:
            return False
        self._reading = (chat_id, index)
        _speak(msgs[index]["text"])
        return True

    def running(self) -> dict | None:
        return self._running

    def _start(self, target, chat=None, pre=None, chat_id=None) -> str:
        tid = uuid.uuid4().hex[:8]
        with self._lock:
            if self._thread is not None:
                raise Busy("Kibo está ocupado con otro turno")
            if pre:
                pre()  # saved under the same lock as the Busy check: two submits can't both get through
            self._events, self._partial = [], ""
            self.sink.begin(tid)  # before the thread exists, so a stop() right after submit is never undone
            self._running = {"id": tid, "chat": chat.id if chat else chat_id}
            self._thread = threading.Thread(target=self._worker, args=(tid, target, chat), daemon=True)
            self._thread.start()
        return tid

    def warm(self, chat_id: str = "") -> None:
        """The owner started typing: load the model now, not when they press Enter. Nothing if it is ready, a turn
        runs, the memory is short or somebody else answers. A Core chat has its own model and instructions to read."""
        chat = chats.load(chat_id) if chat_id else None
        folder = chat.folder if chat and chat.mode == "core" else ""
        busy = self._thread is not None or (self._warming is not None and self._warming.is_alive())
        forced = ui.MODEL_FORCE.get(ui.settings["model"])
        cur = server.current() or {}
        if busy or (cur and not folder) or (forced and forced not in PROFILES):
            return
        if folder and not forced:
            profile, note = core.pick_profile()
        else:
            choice = agent.choose_profile(Route(DEFAULT_SKILL, "routine", False, []), forced)
            profile, note = choice.profile, choice.note
        if note or (cur and (cur["model"] != profile.model or self._read == (cur["pid"], folder))):
            return

        def go():
            try:
                agent.warm(profile, folder)
            except Exception as exc:  # noqa: BLE001  the turn loads it itself, and says what is wrong if it fails
                log.info("could not get ready early: %s", exc)
            self._read = ((server.current() or {}).get("pid"), folder)
        self._warming = threading.Thread(target=go, daemon=True)
        self._warming.start()

    def submit(self, chat_id: str, text: str, files: list[str]) -> str:
        if not text.strip() and not files:
            raise ValueError("Escribe algo o adjunta un archivo")
        chat = chats.load(chat_id)

        def pre():
            chat.messages.append({"role": "user", "text": text, "files": files, "meta": {}})
            chats.save(chat)
        return self._start(lambda tid: self._turn(tid, chat, text, files), chat, pre)

    def voice(self, chat_id: str) -> str:
        self._finish.clear()
        return self._start(self._listen, chat_id=chat_id)

    def finish_voice(self) -> None:
        """«Pulsa otra vez»: stop recording and transcribe what was said (Enter in the terminal)."""
        self._finish.set()

    def forget(self, chat_id: str) -> None:
        self._sessions.pop(chat_id, None)

    def _worker(self, tid, target, chat) -> None:
        prev, stopped = ui._sink, False
        base = len(chat.messages) if chat else 0

        def body():
            nonlocal stopped
            try:
                try:
                    with self._lock:
                        ui.set_sink(self.sink)
                        self._interruptible = True  # stop() injects KeyboardInterrupt only while this is set
                    self.sink.check_cancel()
                    target(tid)
                except KeyboardInterrupt:
                    stopped = True
                except Exception as exc:  # noqa: BLE001
                    if self.sink._cancelled:  # the model server was stopped under it: that is Parar, not a failure
                        stopped = True
                        return
                    log.exception("turn failed")
                    ui.error(f"Algo falló: {exc}")
            finally:
                with self._lock:
                    self._interruptible = False

        def save():
            if chat and chat.id in self._sessions:
                try:
                    reply = self._save(chat, base)
                    if reply and ui.settings["speak"] and not (stopped or self.sink._cancelled):
                        _speak(reply)  # read at the end of every route, with the switch as it is now
                except Exception as exc:  # noqa: BLE001
                    log.exception("could not save chat")
                    ui.error(f"No he podido guardar el chat: {exc}")

        def restore():
            ui.set_sink(prev)

        def free():
            with self._lock:
                self._thread = self._running = None  # free before `done`, so the client may submit right after it

        def done():
            self._emit({"type": "done", "turn": tid, "stopped": stopped or self.sink._cancelled})

        # Body and cleanup are steps of one loop. stop() clears _interruptible right after injecting, so a turn
        # gets at most one injected KeyboardInterrupt, and every bytecode that can run while the flag is set
        # (including the loop's own jump) sits inside the try below; after it is consumed the retry is safe.
        steps, i = [body, save, restore, free, done], 0
        while True:
            try:
                while i < len(steps):
                    steps[i]()
                    i += 1
                break
            except KeyboardInterrupt:
                stopped = True
                i = max(i, 1)  # an interrupt escaping the body is not a reason to run it again
            except Exception:  # noqa: BLE001
                log.exception("turn cleanup failed")
                i += 1

    def _save(self, chat, base: int) -> str:
        try:
            fresh = chats.load(chat.id)
        except KeyError:
            return  # deleted during the turn: stay deleted
        chat.title, chat.archived = fresh.title, fresh.archived  # renamed or archived during the turn: keep it
        ev = self._events
        answers = [e for e in ev if e["type"] == "answer"]
        reply = answers[-1]["text"] if answers else "\n".join(
            e["text"] if e["type"] in TEXT_EVENTS else e["body"] for e in ev if e["type"] in TEXT_EVENTS | {"panel"})
        del chat.messages[base:]
        meta = dict(answers[-1]) if answers else {}
        if not answers and self._partial and self.sink._cancelled:  # Parar: what it had written stays, for both
            reply, meta = self._partial, {"stopped": True}
            self._sessions[chat.id][0].remember(chat.messages[base - 1]["text"], reply)
        if answers:  # what happened after the answer (the edits' result) must survive the reload
            tail = ev[max(i for i, e in enumerate(ev) if e["type"] == "answer") + 1:]
            meta["after"] = [{"type": e["type"], "text": e["text"]} for e in tail if e["type"] in ("ok", "warn", "error")]
            meta["applied"] = [c for e in tail if e["type"] == "changes" for c in e["changes"]]
        if shown := [e for e in ev if e["type"] == "plan"]:  # the checklist as it ended stays with the answer
            meta["plan"] = {"title": shown[-1]["title"], "steps": [  # nothing runs once the turn is over: Parar
                {**s, "status": "stopped" if s["status"] == "running" else s["status"]} for s in shown[-1]["steps"]]}
        made = [c[1:] for c in meta.get("applied", []) if c[:1] == "+" and chat.mode == "chat"]
        made = [n for n in made if (chats.ROOT / "files" / chat.id / n).is_file()]  # a document made in the chat
        chat.messages.append({"role": "kibo", "text": reply, "files": made, "meta": meta})
        chat.turns = [list(t) for t in self._sessions[chat.id][0].turns]
        session = self._sessions[chat.id][0]
        session.private = chat.private = chat.private or session.private  # /nuevo forgets, but the messages stay
        chats.save(chat)
        if chat.mode == "core":
            self._read = ((server.current() or {}).get("pid"), chat.folder)
        return reply if answers else ""

    def _listen(self, tid: str) -> None:
        from .. import voice
        last = [0.0]

        def tick(level, spoke, secs):  # the terminal's meter, as events (about 6 a second)
            if secs - last[0] >= 0.15:
                last[0] = secs
                self._emit({"type": "voice_level", "turn": tid, "level": round(level, 2), "spoke": spoke})
        self._emit({"type": "voice_level", "turn": tid, "level": 0, "spoke": False})  # it listens: not «Pensando…»
        try:
            text = voice.hear(ui.thinking, io.StringIO(), tick, self._finish,
                              lambda words: self._emit({"type": "voice_partial", "turn": tid, "text": words}))
        except voice.MicError as exc:  # the owner's words, not «Algo falló»
            ui.warn(str(exc))
            return
        self.sink.check_cancel()  # record() may swallow the interrupt
        self._emit({"type": "voice_text", "turn": tid, "text": text})

    def _attachments(self, chat_id: str, files: list[str]) -> tuple[str, list[Path]]:
        """(document text for the prompt, image paths for the vision model)."""
        out, images = [], []
        for name in files:
            base = chats.ROOT / "files" / chat_id
            path, ext = base / name, Path(name).suffix.lower()
            try:
                if Path(name).name != name or name in ("", ".", "..") or not path.resolve().is_relative_to(base.resolve()):
                    ui.warn(f"Adjunto no válido: {name}")
                    continue
                if ext in IMAGE_TYPES:
                    images.append(path)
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
        return "".join(out), images

    def _session(self, chat):
        if chat.id in self._sessions:
            return self._sessions[chat.id]
        folder = None
        if chat.mode == "core" and chat.folder:
            ws = core.open_folder(chat.folder)
            folder = core.Folder(ws, ws.overview())
        files_dir = chats.ROOT / "files" / chat.id if chat.mode == "chat" else None
        m = chat.messages
        log = [(a["text"], b["text"]) for a, b in zip(m, m[1:]) if a.get("role") == "user" and b.get("role") == "kibo"]
        session = agent.Session(turns=[tuple(t) for t in chat.turns], folder=folder, log=log, files_dir=files_dir,
                                private=chat.private)
        # reopened after a restart: the chat's last document is still there for «el word de arriba»
        prior = m[:-1] if m and m[-1].get("role") == "user" else m  # not this turn's own message: _turn reads it
        last = next((x["files"] for x in reversed(prior) if x.get("role") == "user" and x.get("files")), [])
        session.docs = self._attachments(chat.id, [f for f in last if Path(f).suffix.lower() not in IMAGE_TYPES])[0]
        self._sessions[chat.id] = (session, folder)
        return self._sessions[chat.id]

    def _turn(self, tid: str, chat, text: str, files: list[str]) -> None:
        from .. import __main__ as main
        try:
            session, folder = self._session(chat)
        except SystemExit as exc:
            ui.error(str(exc))
            self._sessions.pop(chat.id, None)
            return
        docs, images = self._attachments(chat.id, files)
        from .. import vision
        if images or vision.stays_on_photo(text, session):  # a follow-up keeps the vision server loaded
            vision.answer(text + docs, images or [Path(p) for p in session.images], session)
            return
        session.images = []
        if docs:  # apart from the owner's words (2026-12-07: a Word in them was split into steps and searched)
            session.docs, session.docs_at = docs, len(session.log)
            text = text.strip() or "¿De qué trata este documento?"
        self._sessions[chat.id] = (main.run_line(text, session, folder), folder)

    def join(self, timeout: float) -> None:
        """Wait up to `timeout` seconds for the running turn to finish (after stop(), so its chat gets saved)."""
        t = self._thread
        if t is not None:
            t.join(timeout)

    def stop(self) -> None:
        with self._lock:
            t = self._thread
            if t is None:
                return
            self.sink.cancel()
            if self._interruptible and t.is_alive():
                ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(t.ident), ctypes.py_object(KeyboardInterrupt))
                self._interruptible = False  # one injection per turn
        # 2026-12-06: «no me dejaba parar en ningún momento». The turn waits on the model's answer and
        # mlx_lm.server cannot cancel one, so the interrupt only landed minutes later. Stopping the server
        # mid-answer ends it now (the next question loads the model again, a few seconds).
        try:
            cur = server.current() or {}
            # never the model of another Kibo that is running (the terminal's); one left by a closed app is ours
            if cur.get("busy") and (cur.get("owner") == os.getpid() or not server._alive(cur.get("owner") or 0)):
                server.stop()
        except Exception:  # noqa: BLE001
            log.warning("could not stop the model server")
        try:
            try:
                cur = server.current() or {}
            except Exception:  # noqa: BLE001  state file may be mid-write
                cur = {}
            keep = {p for p in (cur.get("pid"), cur.get("watchdog")) if p}
            kids = subprocess.run(["pgrep", "-P", str(os.getpid())], capture_output=True, text=True).stdout.split()
            for pid in (int(p) for p in kids if int(p) not in keep):
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        except OSError:  # no pgrep
            log.warning("could not list child processes")
        finally:
            from .. import __main__ as main
            main._stop_voice()
