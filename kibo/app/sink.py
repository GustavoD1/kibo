"""AppSink: the ui sink of the desktop app. Turns the engine's output calls into event dicts for `emit`."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager

from rich.errors import MarkupError
from rich.text import Text

from .. import ui


def plain(s: str) -> str:
    try:
        return Text.from_markup(s).plain
    except MarkupError:
        return s


class _Status:
    def __init__(self, sink: AppSink):
        self._sink = sink

    def update(self, msg: str) -> None:
        self._sink._emit("thinking", text=plain(msg))


class AppSink:
    def __init__(self, emit: Callable[[dict], None]):
        self._emit_fn = emit
        self._lock = threading.Lock()
        self._turn: str | None = None
        self._cancelled = False
        self._partial_at = 0.0
        self._questions: dict[str, dict] = {}  # qid -> {"ev": Event, "box": [value], "cancelled": bool}

    def _emit(self, type: str, **data) -> None:
        self._emit_fn({"type": type, "turn": self._turn, **data})

    def begin(self, turn_id: str) -> None:
        with self._lock:
            self._turn, self._cancelled = turn_id, False

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            for q in self._questions.values():
                q["cancelled"] = True  # per question: a later begin() must not turn this into an answer
                q["ev"].set()

    def check_cancel(self) -> None:
        if self._cancelled:
            raise KeyboardInterrupt

    def answer_question(self, qid: str, value: str) -> bool:
        with self._lock:
            q = self._questions.pop(qid, None)
        if q is None:
            return False
        q["box"].append(value)
        q["ev"].set()
        return True

    def ask(self, question: str, default: str = "", options: list[tuple[str, str]] | None = None) -> str:
        qid, q = uuid.uuid4().hex[:8], {"ev": threading.Event(), "box": [], "cancelled": False}
        with self._lock:
            if self._cancelled:
                raise KeyboardInterrupt
            self._questions[qid] = q
        self._emit("question", id=qid, text=plain(question), default=default,
                   options=None if options is None else [{"key": k, "label": plain(label)} for k, label in options])
        try:
            while not q["ev"].wait(0.5):  # a timeout loop lets an async KeyboardInterrupt be delivered
                pass
        finally:
            with self._lock:
                self._questions.pop(qid, None)
        if q["cancelled"]:
            raise KeyboardInterrupt
        return (q["box"][0].strip().lower() if q["box"] else "") or default

    @contextmanager
    def thinking(self, msg: str):
        self._emit("thinking", text=plain(msg))
        try:
            yield _Status(self)
        finally:
            self._emit("thinking_end")

    def answer(self, text: str, model: str, seconds: float, changes=None, warnings=None, trace=None, bad=None,
               extra: str = "", urls=None, keep_paths: bool = False) -> None:
        body, sources, urls, warnings, trace = ui.prepare_answer(
            text, model, changes, warnings, trace, bad, urls, keep_paths)
        self._emit("answer", text=body, model=model, model_label=ui.MODEL_LABEL.get(model, model), seconds=seconds,
                   sources=sources, urls=urls, warnings=warnings, trace=trace, changes=list(changes or []),
                   extra=extra)

    def partial(self, text: str) -> None:
        if time.monotonic() - self._partial_at >= 0.05:  # 20 a second is all the eye needs
            self._partial_at = time.monotonic()
            self._emit("partial", text=text)

    def changes(self, items: list[str]) -> None:
        self._emit("changes", changes=list(items))

    def info(self, msg: str) -> None:
        self._emit("info", text=plain(msg))

    def warn(self, msg: str) -> None:
        self._emit("warn", text=plain(msg))

    def error(self, msg: str) -> None:
        self._emit("error", text=plain(msg))

    def ok(self, msg: str) -> None:
        self._emit("ok", text=plain(msg))

    def step(self, i: int, n: int, text: str) -> None:
        self._emit("step", i=i, n=n, text=plain(text))

    def plan(self, title: str, steps: list[dict]) -> None:
        self._emit("plan", title=plain(title), steps=[{**st, "title": plain(st["title"])} for st in steps])

    def panel(self, body: str, title: str = "", kind: str = "text", subtitle: str = "") -> None:
        self._emit("panel", title=plain(title), body=body, kind=kind,
                   subtitle=plain(subtitle))

    def say(self, text: str) -> None:
        self._emit("say", text=plain(text))

    def clear(self) -> None:  # the app has no screen to clear
        pass
