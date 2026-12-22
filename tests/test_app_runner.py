import threading
import time
from dataclasses import replace

import pytest

from kibo import __main__ as main
from kibo import server, ui
from kibo.app import chats
from kibo.app.runner import Busy, Runner
from kibo.config import PROFILES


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
    fake(monkeypatch, lambda text, session, folder, confirm=None: seen.append((text, session.docs)) or session)
    chat = chats.new("chat")
    chats.save(chat)
    d = chats.ROOT / "files" / chat.id
    d.mkdir(parents=True)
    (d / "a.txt").write_text("contenido de a")
    runner.submit(chat.id, "lee", ["a.txt"])
    wait()
    # 2026-12-07: the document goes apart from the owner's words (it was split into «1 de 2 / 2 de 2»)
    assert seen[0][0] == "lee" and "[Adjunto: a.txt]\ncontenido de a" in seen[0][1]
    assert not any(e["type"] == "warn" and "fotos" in e["text"] for e in events)
    runner.submit(chat.id, "¿y quién lo escribió?", [])  # a follow-up still has it
    wait()
    assert "contenido de a" in seen[1][1]
    reopened = Runner(lambda ev: None)  # the app restarted: the chat's last document is read again
    assert "contenido de a" in reopened._session(chats.load(chat.id))[0].docs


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


def test_rename_during_turn_is_kept(env, monkeypatch):
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        chats.update(chat.id, title="Nuevo nombre", archived=True)
        ui.answer("hola", "gemma", 0.1)
        return session
    fake(monkeypatch, run_line)
    chat = mkchat()
    runner.submit(chat.id, "t", [])
    wait()
    got = chats.load(chat.id)
    assert (got.title, got.archived, got.messages[-1]["text"]) == ("Nuevo nombre", True, "hola")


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


@pytest.fixture
def photo(env, monkeypatch):
    """A chat with f.jpg and a.txt on disk; vision.answer and run_line record what they get."""
    from kibo import vision
    runner, events, wait = env
    calls = {"vision": [], "line": []}

    def answer(text, images, session):
        calls["vision"].append((text, list(images)))
        ui.answer("ok", "diario", 0.1)
        session.remember(text, "ok")
        session.images = [str(p) for p in images]
        return "ok"
    monkeypatch.setattr(vision, "answer", answer)
    fake(monkeypatch, lambda text, session, folder, confirm=None: calls["line"].append(text) or session)
    chat = chats.new("chat")
    chats.save(chat)
    d = chats.ROOT / "files" / chat.id
    d.mkdir(parents=True)
    (d / "f.jpg").write_bytes(b"jpg")
    (d / "a.txt").write_text("contenido de a")
    return runner, events, wait, chat, d, calls


def test_image_turn_goes_to_vision(photo):
    runner, events, wait, chat, d, calls = photo
    runner.submit(chat.id, "¿qué es?", ["f.jpg", "a.txt"])
    wait()
    text, images = calls["vision"][0]
    assert images == [d / "f.jpg"] and "[Adjunto: a.txt]" in text and calls["line"] == []
    assert chats.load(chat.id).messages[-1]["text"] == "ok"


def test_follow_up_reuses_last_image(photo):
    runner, events, wait, chat, d, calls = photo
    runner.submit(chat.id, "¿qué es?", ["f.jpg"])
    wait()
    runner.submit(chat.id, "¿y el fondo?", [])
    wait()
    assert len(calls["vision"]) == 2 and [str(p) for p in calls["vision"][1][1]] == [str(d / "f.jpg")]


def test_new_topic_leaves_vision(photo):
    runner, events, wait, chat, d, calls = photo
    runner.submit(chat.id, "¿qué es?", ["f.jpg"])
    wait()
    runner.submit(chat.id, "cuéntame qué proyectos tengo abiertos ahora mismo", [])
    wait()
    assert calls["line"] == ["cuéntame qué proyectos tengo abiertos ahora mismo"]
    assert runner._sessions[chat.id][0].images == []


def test_command_never_goes_to_vision(photo):
    runner, events, wait, chat, d, calls = photo
    runner.submit(chat.id, "¿qué es?", ["f.jpg"])
    wait()
    runner.submit(chat.id, "/estado", [])
    wait()
    assert calls["line"] == ["/estado"] and len(calls["vision"]) == 1


def test_vision_bad_image_frees_runner(env, monkeypatch):
    from kibo import vision
    from kibo.config import Profile
    runner, events, wait = env
    monkeypatch.setattr(vision, "pick_profile",
                        lambda: (Profile("diario", "mlx-community/Qwen3.5-9B-4bit", 7.1, 8192, ""), ""))
    monkeypatch.setattr(vision.router, "wants_web", lambda text: "")
    monkeypatch.setattr(vision.server, "ensure", lambda *a, **k: None)
    chat = chats.new("chat")
    chats.save(chat)
    d = chats.ROOT / "files" / chat.id
    d.mkdir(parents=True)
    (d / "f.jpg").write_text("no es una foto")
    runner.submit(chat.id, "¿qué es?", ["f.jpg"])
    wait()
    assert any(e["type"] == "error" and "f.jpg" in e["text"] for e in events)
    fake(monkeypatch, lambda text, session, folder, confirm=None: session)
    runner.submit(chat.id, "hola", [])  # not Busy
    wait()


def test_photo_answer_is_spoken(photo, monkeypatch):
    from kibo.app import runner as runner_mod
    runner, events, wait, chat, d, calls = photo
    spoken = []
    monkeypatch.setattr(runner_mod, "_speak", spoken.append)
    monkeypatch.setitem(ui.settings, "speak", True)
    runner.submit(chat.id, "¿qué es?", ["f.jpg"])
    wait()
    assert spoken == ["ok"]


def test_action_after_photo_goes_to_text(photo, monkeypatch):
    from kibo import vision
    runner, events, wait, chat, d, calls = photo
    runner.submit(chat.id, "¿qué es?", ["f.jpg"])
    wait()
    monkeypatch.setattr(vision, "stays_on_photo", lambda text, session: False)
    runner.submit(chat.id, "guarda esto en una nota", [])
    wait()
    assert calls["line"] == ["guarda esto en una nota"] and len(calls["vision"]) == 1


def test_save_keeps_lines_after_the_answer_and_applied(env, monkeypatch):
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        ui.ok("antes")
        ui.answer("He propuesto el cambio", "gemma", 0.1)
        ui.changes(["~app.py"])
        ui.ok("Hecho: app.py. /deshacer lo revierte.")
        ui.warn("ojo")
        ui.info("no se guarda")
        session.turns.append((text, "x"))
        return session
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "cambia", [])
    wait()
    meta = chats.load(chat.id).messages[1]["meta"]
    assert meta["after"] == [{"type": "ok", "text": "Hecho: app.py. /deshacer lo revierte."}, {"type": "warn", "text": "ojo"}]
    assert meta["applied"] == ["~app.py"]


def test_running_reports_turn_and_chat(env, monkeypatch):
    runner, events, wait = env
    go = threading.Event()

    def run_line(text, session, folder, confirm=None):
        go.wait(5)
        return session
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    assert runner.running() is None
    tid = runner.submit(chat.id, "hola", [])
    assert runner.running() == {"id": tid, "chat": chat.id}
    go.set()
    wait()
    assert runner.running() is None


def test_reopened_chat_has_the_whole_conversation_for_save_chat(env, monkeypatch):
    runner, events, wait = env
    seen = []

    def run_line(text, session, folder, confirm=None):
        seen.append(list(session.log))
        return session
    fake(monkeypatch, run_line)
    chat = mkchat()
    chat.messages = [{"role": "user", "text": "a", "files": [], "meta": {}},
                     {"role": "kibo", "text": "A" * 9000, "files": [], "meta": {}}]
    chats.save(chat)
    runner.submit(chat.id, "guarda este chat", [])
    wait()
    assert seen == [[("a", "A" * 9000)]]


def test_voice_streams_the_meter_and_finish_reaches_record(env, monkeypatch):
    from kibo import voice
    runner, events, wait = env
    got = {}

    def hear(status, out, on_tick, finish, on_text):
        for i in range(5):
            on_tick(0.5, i > 2, i * 0.2)
        on_text("ho")
        runner.finish_voice()
        got["finish"] = finish.is_set()
        return "hola"
    monkeypatch.setattr(voice, "hear", hear)
    chat = mkchat()
    runner.voice(chat.id)
    wait()
    levels = [e for e in events if e["type"] == "voice_level"]
    assert got["finish"] and len(levels) >= 2 and levels[-1]["spoke"] is True
    assert [(e["type"], e["text"]) for e in events if e["type"] in ("voice_partial", "voice_text")] == [
        ("voice_partial", "ho"), ("voice_text", "hola")]


def test_an_empty_message_starts_no_turn(env):
    # 2026-12-05: POST /messages with {"text": ""} started a model turn on nothing.
    runner, events, _ = env
    chat = chats.new("chat")
    chats.save(chat)
    for text in ("", "   \n"):
        with pytest.raises(ValueError):
            runner.submit(chat.id, text, [])
    assert chats.load(chat.id).messages == [] and events == []


def test_a_document_made_in_the_chat_is_attached_to_the_answer(env, monkeypatch):
    """2026-12-05: «que te salga ahí para descargártelo, como en un chat normal de Claude»."""
    runner, events, wait = env
    chat = chats.new("chat")
    chats.save(chat)

    def run_line(text, session, folder, confirm=None):
        assert session.files_dir == chats.ROOT / "files" / chat.id
        session.files_dir.mkdir(parents=True, exist_ok=True)
        (session.files_dir / "Informe.docx").write_bytes(b"x")
        ui.answer("Propongo crear Informe.docx", "gemma", 0.1)
        ui.changes(["+Informe.docx", "+falta.docx"])
        session.turns.append((text, "x"))
        return session
    fake(monkeypatch, run_line)
    runner.submit(chat.id, "créame un Word", [])
    wait()
    assert chats.load(chat.id).messages[1]["files"] == ["Informe.docx"]


def test_read_aloud_follows_the_switch_whenever_it_moves(env, monkeypatch):
    """2026-12-06: switched on while Kibo was searching, nothing was read. Now the saved answer of any route is
    read if the switch (Ajustes) is on at the end."""
    from kibo import voice
    from kibo.app import runner as runner_mod
    runner, events, wait = env
    spoken = []
    monkeypatch.setattr(runner_mod, "_speak", spoken.append)
    monkeypatch.setattr(voice, "stop_speaking", lambda: None)
    monkeypatch.setitem(ui.settings, "speak", False)
    gate = threading.Event()

    def run_line(text, session, folder, confirm=None):
        gate.wait(5)  # «searching»: the owner flips the switch now
        ui.answer("Aquí tienes", "diario", 0.1)
        session.turns.append((text, "Aquí tienes"))
        return session
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "busca", [])
    runner.settings(speak=True)  # mid-turn: nothing to read yet
    assert spoken == []
    gate.set()
    wait()
    assert spoken == ["Aquí tienes"]


def test_speaker_icon_reads_that_answer_and_a_second_press_stops_it(env, monkeypatch):
    """2026-12-06: the owner wants to hear an earlier answer, not only the last one."""
    from kibo import voice
    from kibo.app import runner as runner_mod
    runner, _, _ = env
    spoken, stops = [], []
    monkeypatch.setattr(runner_mod, "_speak", spoken.append)
    monkeypatch.setattr(voice, "stop_speaking", lambda: stops.append(1))
    monkeypatch.setattr(voice, "busy", lambda: True)
    chat = chats.new("chat")
    chat.messages = [{"role": "user", "text": "hola"}, {"role": "kibo", "text": "Primera"},
                     {"role": "user", "text": "otra"}, {"role": "kibo", "text": "Segunda"}]
    chats.save(chat)
    assert runner.read_aloud(chat.id, 1) is True and spoken == ["Primera"]
    assert runner.read_aloud(chat.id, 1) is False and spoken == ["Primera"]  # same one again: stop
    assert runner.read_aloud(chat.id, 3) is True and spoken == ["Primera", "Segunda"]
    assert runner.read_aloud(chat.id, None) is False and len(stops) == 4
    with pytest.raises(ValueError):
        runner.read_aloud(chat.id, 0)  # the owner's own message


def test_switching_off_while_synthesizing_never_starts_the_voice(monkeypatch):
    from kibo import voice
    started = []
    monkeypatch.setattr(voice.subprocess, "Popen", lambda *a, **k: started.append(a))

    def synth(*a, **k):
        voice.stop_speaking()  # the owner switches it off while Piper is still working
        raise RuntimeError("no piper")  # → the `say` fallback, which must not start either
    monkeypatch.setattr(voice, "_voice", synth)
    voice.speak("Hola, esto es largo")
    assert started == []


def test_the_plan_checklist_stays_with_the_answer(env, monkeypatch):
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        ui.plan("rutina", [{"title": "uno", "who": "Kibo (local)", "status": "running", "result": ""}])
        ui.plan("rutina", [{"title": "uno", "who": "Kibo (local)", "status": "done", "result": "hecho"}])
        ui.answer("hecho", "diario", 0.1)
        session.turns.append((text, "hecho"))
        return session
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "planifica una rutina", [])
    wait()
    meta = chats.load(chat.id).messages[1]["meta"]
    assert meta["plan"] == {"title": "rutina", "steps": [{"title": "uno", "who": "Kibo (local)", "status": "done",
                                                          "result": "hecho"}]}


def test_a_stopped_plan_is_saved_with_its_step_stopped_not_running(env, monkeypatch):
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        ui.plan("rutina", [{"title": "uno", "who": "Kibo (local)", "status": "running", "result": ""}])
        raise KeyboardInterrupt
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "planifica una rutina", [])
    wait()
    assert chats.load(chat.id).messages[1]["meta"]["plan"]["steps"][0]["status"] == "stopped"


def test_parar_stops_the_model_mid_answer(env, monkeypatch):
    """2026-12-06: «no me dejaba parar en ningún momento»: mlx_lm.server can't cancel, so the turn waited on it."""
    runner, events, wait = env
    stopped, gate = [], threading.Event()
    import os
    monkeypatch.setattr(server, "current", lambda: {"pid": 1, "busy": True, "owner": os.getpid()})

    def server_stop(only_mine=False):
        stopped.append(only_mine)
        gate.set()  # the blocked request fails as the server goes away
    monkeypatch.setattr(server, "stop", server_stop)

    def run_line(text, session, folder, confirm=None):
        gate.wait(5)
        raise RuntimeError("Connection error.")
    fake(monkeypatch, run_line)
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "algo largo", [])
    runner.stop()
    wait()
    assert stopped == [False]
    assert not [e for e in events if e["type"] == "error"]  # Parar, not «Algo falló»
    assert events[-1] == {"type": "done", "turn": events[-1]["turn"], "stopped": True}


def test_parar_never_stops_the_model_of_another_running_kibo(env, monkeypatch):
    import os
    runner, events, wait = env
    stopped, gate = [], threading.Event()
    monkeypatch.setattr(server, "current", lambda: {"pid": 1, "busy": True, "owner": os.getppid()})  # alive, not us
    monkeypatch.setattr(server, "stop", lambda only_mine=False: stopped.append(1))
    fake(monkeypatch, lambda *a, **k: gate.wait(5))
    chat = chats.new("chat")
    chats.save(chat)
    runner.submit(chat.id, "algo", [])
    runner.stop()
    gate.set()
    wait()
    assert stopped == []


def test_the_answer_shows_while_it_is_written_and_stop_keeps_it(env, monkeypatch):
    # 2026-12-22: every answer appeared whole at the end; stopping one threw away what was already written
    runner, events, wait = env

    def run_line(text, session, folder, confirm=None):
        ui.partial("Un LLM es")
        time.sleep(0.06)
        ui.partial("Un LLM es un modelo")
        runner.sink._cancelled = True
        raise KeyboardInterrupt
    fake(monkeypatch, run_line)
    chat = mkchat()
    runner.submit(chat.id, "¿Qué es un LLM?", [])
    wait()
    assert [e["text"] for e in events if e["type"] == "partial"] == ["Un LLM es", "Un LLM es un modelo"]
    last = chats.load(chat.id)
    assert last.messages[-1]["text"] == "Un LLM es un modelo" and last.messages[-1]["meta"] == {"stopped": True}
    assert last.turns == [["¿Qué es un LLM?", "Un LLM es un modelo"]]  # «continúa» knows where it was


def test_typing_gets_the_model_ready_once_and_only_if_kibo_answers(env, monkeypatch):
    from kibo.app import runner as mod
    runner, _, _ = env
    warmed = []
    monkeypatch.setattr(mod.server, "current", lambda: None)
    monkeypatch.setattr(mod.agent, "warm", lambda p, folder="": (warmed.append((p.name, folder)), time.sleep(0.2)))
    monkeypatch.setattr(mod.agent, "choose_profile", lambda r, f: mod.agent.Choice(PROFILES["diario"], 20.0))
    monkeypatch.setitem(ui.settings, "model", "apple")
    runner.warm()
    monkeypatch.setitem(ui.settings, "model", "auto")
    runner.warm()
    runner.warm()  # still at it
    runner._warming.join()
    monkeypatch.setattr(mod.agent, "choose_profile", lambda r, f: mod.agent.Choice(PROFILES["diario"], 2.0, "poca RAM"))
    runner.warm()
    assert warmed == [("diario", "")]
    # a Core chat has its own model, and its folder's instructions to read: once per folder
    code = replace(PROFILES["diario"], name="code")
    monkeypatch.setattr(mod.core, "pick_profile", lambda: (code, ""))
    chat = chats.new("core")
    chat.folder = str(chats.ROOT)
    chats.save(chat)
    runner.warm(chat.id)
    runner._warming.join()
    monkeypatch.setattr(mod.server, "current", lambda: {"pid": 7, "model": code.model})
    runner.warm(chat.id)
    runner._warming.join()
    runner.warm(chat.id)
    assert warmed[1:] == [("code", chat.folder)] * 2
