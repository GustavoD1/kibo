import threading

import pytest

from kibo import __main__ as main
from kibo import server, ui
from kibo.app import chats
from kibo.app.runner import Busy, Runner


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(chats, "ROOT", tmp_path / "chats")
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(main, "_stop_voice", lambda: None)
    events, done = [], threading.Event()

    def emit(ev):
        events.append(ev)
        if ev["type"] == "done":
            done.set()
    runner = Runner(emit)

    def wait():
        assert done.wait(5), "no done event"
        done.clear()
    return runner, events, wait


def fake(monkeypatch, fn):
    monkeypatch.setattr(main, "run_line", fn)


def test_turn_saves_message_and_done(env, monkeypatch):
    runner, events, wait = env
    seen = []

    def run_line(text, session, folder, confirm=None):
        seen.append(text)
        ui.answer("hola", "gemma", 0.1)
        session.turns.append((text, "hola"))
        return session
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    tid = runner.submit(chat.id, "buenas", [])
    wait()
    assert events[-1] == {"type": "done", "turn": tid, "stopped": False}
    got = chats.load(chat.id)
    assert [m["role"] for m in got.messages] == ["user", "kibo"]
    assert got.messages[1]["text"] == "hola" and got.messages[1]["meta"]["type"] == "answer"
    assert got.turns == [["buenas", "hola"]]


def test_busy_and_stop_during_ask(env, monkeypatch):
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        if text == "pregunta":
            ui.ask("¿Sigo?", "n")
        return session
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "pregunta", [])
    for _ in range(500):
        if any(e["type"] == "question" for e in events):
            break
        threading.Event().wait(0.01)
    with pytest.raises(Busy):
        runner.submit(chat.id, "otro", [])
    runner.stop()
    wait()
    assert events[-1]["stopped"] is True
    runner.submit(chat.id, "libre", [])
    wait()
    assert events[-1]["stopped"] is False


def test_attachments(env, monkeypatch):
    runner, events, wait = env
    seen = []
    fake(monkeypatch, lambda text, session, folder, confirm=None: seen.append(text) or session)
    chat = chats.new("chat")
    chats.save(chat)
    d = chats.ROOT / "files" / chat.id
    d.mkdir(parents=True)
    (d / "a.txt").write_text("contenido de a")
    runner.submit(chat.id, "lee", ["a.txt", "f.jpg"])
    wait()
    assert "[Adjunto: a.txt]\ncontenido de a" in seen[0]
    assert any(e["type"] == "warn" and "fotos" in e["text"] for e in events)


def test_error_frees_runner(env, monkeypatch):
    runner, events, wait = env

    def boom(*a, **k):
        raise RuntimeError("x")
    fake(monkeypatch, boom)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "t", [])
    wait()
    assert any(e["type"] == "error" and "Algo falló" in e["text"] for e in events)
    runner.submit(chat.id, "t", [])
    wait()


def test_settings_rejects_unknown_model(env):
    with pytest.raises(ValueError):
        env[0].settings(model="no-existe")


def mkchat(**kw):
    chat = chats.new("chat", **kw)
    chats.save(chat)
    return chat


def test_core_chat_session_has_folder(env, monkeypatch, tmp_path):
    runner, events, wait = env
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "a.txt").write_text("x")
    got = []
    fake(monkeypatch, lambda text, session, folder, confirm=None: got.append(session.folder) or session)
    chat = chats.new("core", str(proj))
    chats.save(chat)
    runner.submit(chat.id, "hola", [])
    wait()
    assert got[0] is not None


def test_stop_right_after_submit(env, monkeypatch):
    runner, events, wait = env
    fake(monkeypatch, lambda text, session, folder, confirm=None: ui.ask("¿?", "n") and session)
    chat = mkchat()
    runner.submit(chat.id, "t", [])
    runner.stop()
    wait()
    assert events[-1]["stopped"] is True
    fake(monkeypatch, lambda text, session, folder, confirm=None: session)
    runner.submit(chat.id, "t", [])
    wait()


def test_stop_racing_end_of_turn(env, monkeypatch):
    runner, events, wait = env
    fake(monkeypatch, lambda text, session, folder, confirm=None: session)
    chat = mkchat()
    for _ in range(40):
        runner.submit(chat.id, "t", [])
        runner.stop()
        wait()
    assert [e for e in events if e["type"] == "done"].__len__() == 40
    assert ui._sink is None
    runner.submit(chat.id, "t", [])
    wait()


def test_traversal_attachment_rejected(env, monkeypatch, tmp_path):
    runner, events, wait = env
    seen = []
    fake(monkeypatch, lambda text, session, folder, confirm=None: seen.append(text) or session)
    chat = mkchat()
    (chats.ROOT / "files" / chat.id).mkdir(parents=True)
    (tmp_path / "secreto.md").write_text("SECRETO")
    runner.submit(chat.id, "lee", ["../../../secreto.md", str(tmp_path / "secreto.md")])
    wait()
    assert "SECRETO" not in seen[0]
    assert sum(e["type"] == "warn" for e in events) == 2


def test_deleted_chat_stays_deleted(env, monkeypatch):
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        chats.delete(chat.id)
        return session
    fake(monkeypatch, run_line)
    chat = mkchat()
    runner.submit(chat.id, "t", [])
    wait()
    with pytest.raises(KeyError):
        chats.load(chat.id)


def test_stop_injected_at_body_exit(env, monkeypatch):
    runner, events, wait = env
    fake(monkeypatch, lambda text, session, folder, confirm=None: session)
    chat = mkchat()

    def local(frame, event, arg):
        if event == "return":
            runner.stop()  # from the worker itself: the interrupt is pending exactly as the body ends
        return local

    def tracer(frame, event, arg):
        c = frame.f_code
        return local if c.co_name == "<lambda>" and c.co_filename.endswith("runner.py") else None
    threading.settrace(tracer)
    try:
        for _ in range(20):
            runner.submit(chat.id, "t", [])
            wait()
    finally:
        threading.settrace(None)
    assert sum(e["type"] == "done" for e in events) == 20
    assert ui._sink is None
    runner.submit(chat.id, "t", [])
    wait()


def test_save_failure_is_reported(env, monkeypatch):
    runner, events, wait = env
    fake(monkeypatch, lambda text, session, folder, confirm=None: session)
    chat = mkchat()
    real = chats.save
    monkeypatch.setattr(chats, "save", lambda c: (_ for _ in ()).throw(OSError("disco lleno")) if len(c.messages) > 1 else real(c))
    runner.submit(chat.id, "t", [])
    wait()
    assert any(e["type"] == "error" and "guardar" in e["text"] for e in events)


def test_settings_model_prints_nothing(env, rec_sink):
    old = ui.settings["model"]
    try:
        assert env[0].settings(model="auto")["model"] == "auto"
        assert rec_sink.calls == []  # an ok() here could land in a running turn's events
    finally:
        ui.settings["model"] = old


LOCK_CHILD = """
import fcntl, sys, time
f = open(sys.argv[1], "w"); fcntl.flock(f, fcntl.LOCK_EX)
open(sys.argv[2], "w").close()
time.sleep(30)
"""


def test_stop_while_waiting_for_the_model_lock(env, monkeypatch, tmp_path):
    import subprocess
    import sys
    import time
    runner, events, _ = env
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    ready = tmp_path / "ready"
    child = subprocess.Popen([sys.executable, "-c", LOCK_CHILD, str(tmp_path / "model.lock"), str(ready)])
    monkeypatch.setattr(server, "current", lambda: {"pid": child.pid})  # stop() spares it, so the lock stays held
    try:
        deadline = time.time() + 5
        while not ready.exists():
            assert time.time() < deadline and child.poll() is None, "child never took the lock"
            time.sleep(0.01)

        def run_line(text, session, folder, confirm=None):
            with server.model_lock():
                pass
            return session
        fake(monkeypatch, run_line)
        chat = mkchat()
        runner.submit(chat.id, "t", [])
        deadline = time.time() + 5
        while not any(e["type"] == "info" and "Otro Kibo" in e["text"] for e in events):
            assert time.time() < deadline, "never waited for the lock"
            time.sleep(0.01)
        t = time.time()
        runner.stop()
        deadline = t + 1.5
        while not any(e["type"] == "done" for e in events):
            assert time.time() < deadline, "Stop did not end a turn waiting for the model lock"
            time.sleep(0.01)
        assert events[-1]["stopped"] is True
        assert server._lock_holders == [] and server._lock_file is None
    finally:
        child.kill()
        child.wait()
