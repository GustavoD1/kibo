import os
import subprocess
import sys
import time

import pytest

from kibo import server

CHILD = """
import fcntl, sys, time
f = open(sys.argv[1], "w"); fcntl.flock(f, fcntl.LOCK_EX)
open(sys.argv[2], "w").close()
time.sleep(0.5)
"""


def test_second_lock_waits_and_says_so(rec_sink, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    ready = tmp_path / "ready"
    child = subprocess.Popen([sys.executable, "-c", CHILD, str(tmp_path / "model.lock"), str(ready)])
    try:
        deadline = time.time() + 5
        while not ready.exists():
            assert time.time() < deadline and child.poll() is None, "child never took the lock"
            time.sleep(0.01)
        t = time.time()
        with server.model_lock():
            waited = time.time() - t
    finally:
        child.kill()
        child.wait()
    assert waited >= 0.3
    assert any(c[0] == "info" and "Otro Kibo" in c[1][0] for c in rec_sink.calls)


def test_lock_is_reentrant_and_released(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "STATE_DIR", tmp_path / "new")  # missing dir is created
    with server.model_lock():
        with server.model_lock():
            pass
    with server.model_lock():  # released: taking it again must not block
        pass
    assert (tmp_path / "new" / "model.lock").exists()


def test_lock_released_on_exception(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    try:
        with server.model_lock():
            raise KeyboardInterrupt
    except KeyboardInterrupt:
        pass
    assert server._lock_holders == [] and server._lock_file is None
    with server.model_lock():
        pass


def test_stop_only_mine_leaves_foreign_server(tmp_path, monkeypatch):
    state = tmp_path / "server.json"
    state.write_text('{"pid": 424242, "owner": %d}' % (os.getpid() + 1))
    killed = []
    monkeypatch.setattr(server, "STATE", state)
    monkeypatch.setattr(server, "_alive", lambda pid: True)
    monkeypatch.setattr(server.os, "kill", lambda *a: killed.append(a))
    server.stop(only_mine=True)
    assert killed == [] and state.exists()


def test_one_shot_question_takes_the_lock(tmp_path, monkeypatch):
    import contextlib

    from kibo import __main__ as cli
    events = []

    @contextlib.contextmanager
    def fake_lock():
        events.append("in")
        yield
        events.append("out")

    monkeypatch.setattr(server, "model_lock", fake_lock)
    monkeypatch.setattr(cli, "handle", lambda *a, **k: events.append("handle"))
    monkeypatch.setattr(sys, "argv", ["kibo", "hola", "qué", "tal"])
    assert cli.main() == 0
    assert events == ["in", "handle", "out"]


def test_stop_mine_if_idle_while_this_process_holds_the_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    calls = []
    monkeypatch.setattr(server, "stop", lambda only_mine=False: calls.append(only_mine))
    with server.model_lock():  # the app's own turn is still generating
        server.stop_mine_if_idle()
    assert calls == [True]


def test_parar_does_not_cut_another_kibos_answer(tmp_path, monkeypatch):
    # 2026-12-05: `kibo --parar` unloaded the model in the middle of live_edits.
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    stopped = []
    monkeypatch.setattr(server, "stop", lambda only_mine=False: stopped.append(1))
    ready = tmp_path / "ready"
    child = subprocess.Popen([sys.executable, "-c", CHILD, str(tmp_path / "model.lock"), str(ready)])
    try:
        deadline = time.time() + 5
        while not ready.exists():
            assert time.time() < deadline and child.poll() is None, "child never took the lock"
            time.sleep(0.01)
        assert server.stop_if_free() is False and stopped == []
    finally:
        child.kill()
        child.wait()
    assert server.stop_if_free() is True and stopped == [1]


def test_getting_ready_early_never_replaces_a_loaded_model(monkeypatch):
    """Typing loads the daily model ahead; if a turn has just loaded another one, that turn is using it."""
    from kibo.config import PROFILES
    started = []
    monkeypatch.setattr(server, "_ensure", lambda p, *a: started.append(p.name))
    monkeypatch.setattr(server, "current", lambda: {"pid": 1, "model": "otro"})
    with pytest.raises(RuntimeError):
        server.ensure(PROFILES["diario"], early=True)
    server.ensure(PROFILES["diario"])
    assert started == ["diario"]
