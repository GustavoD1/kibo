import json
import os

import pytest

from kibo import server
from kibo.config import HOST, PORT, Profile

P = Profile("diario", "mlx-community/Qwen3.5-9B-4bit", 5.5, 8192, "", kv_bits=8)


class FakeProc:
    pid = 999999

    def poll(self):
        return None


@pytest.fixture
def spawned(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    monkeypatch.setattr(server, "STATE", tmp_path / "server.json")
    monkeypatch.setattr(server, "LOG", tmp_path / "server.log")
    monkeypatch.setattr(server, "_ready", lambda: True)
    monkeypatch.setattr(server.subprocess, "Popen", lambda argv, **k: calls.append(argv) or FakeProc())
    monkeypatch.setattr(server, "_alive", lambda pid: True)
    return calls


def _state(**kw):
    server.STATE.write_text(json.dumps({"pid": os.getpid(), "model": P.model, "profile": "diario",
                                        "est_gb": 5.5, **kw}))


def test_ensure_vision_starts_mlx_vlm(spawned):
    server.ensure(P, vision=True)
    argv = [str(a) for a in spawned[0]]
    i = argv.index("-m")
    assert argv[i:i + 8] == ["-m", "mlx_vlm.server", "--model", P.model, "--host", HOST, "--port", str(PORT)]
    assert not any("mlx_lm" in a for a in argv)
    assert json.loads(server.STATE.read_text())["kind"] == "vision"


def test_ensure_text_unchanged(spawned):
    server.ensure(P)
    argv = [str(a) for a in spawned[0]]
    assert argv[argv.index("-m") + 1:argv.index("-m") + 3] == ["mlx_lm", "server"]
    assert "--kv-bits" not in argv  # with it mlx_lm reads its instructions again before every answer
    assert json.loads(server.STATE.read_text())["kind"] == "text"


def test_ensure_reuses_same_kind(spawned):
    _state(kind="vision")
    server.ensure(P, vision=True)
    assert spawned == []


def test_ensure_restarts_when_kind_differs(spawned, monkeypatch):
    stopped = []
    monkeypatch.setattr(server, "stop", lambda only_mine=False: stopped.append(1))
    _state(kind="vision")
    server.ensure(P)
    assert stopped and "mlx_lm" in [str(a) for a in spawned[0]]


def test_missing_kind_reads_as_text(spawned):
    _state()  # a server started before this version
    server.ensure(P)
    assert spawned == []


def test_watchdog_exits_when_its_server_was_replaced(monkeypatch):
    stopped = []
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    monkeypatch.setattr(server, "current", lambda: {"pid": 2, "profile": "diario", "last_used": 0})
    monkeypatch.setattr(server, "stop", lambda only_mine=False: stopped.append(1))
    server.watchdog(1)  # started for server 1; server 2 has its own watchdog
    assert stopped == []


def test_ensure_starts_watchdog_for_its_server(spawned):
    server.ensure(P)
    assert any(f"watchdog({FakeProc.pid})" in " ".join(map(str, argv)) for argv in spawned[1:])
