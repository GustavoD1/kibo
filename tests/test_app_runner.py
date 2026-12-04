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
