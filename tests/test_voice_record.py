"""Microphone recording: the owner's real levels (voice-debug.log, 2026-12-05) and a slow first open."""

import io
import sys
import threading
import time
import types

import numpy as np
import pytest

from kibo import voice


def test_threshold_hears_the_owner_at_half_input_volume():
    # 11:45 in the app: room floor 9 and 18, his voice peaked at 179 and 114 → never heard with the old 250
    assert voice.threshold_for(9) < 114 and voice.threshold_for(18) < 114
    assert voice.threshold_for(0) >= 40       # a silent room is not «speech» because of a click
    assert voice.threshold_for(1000) == 1500  # a noisy room keeps the cap


def _fake_sd(monkeypatch, open_delay: float, level: int):
    streams = []

    class Stream:
        def __init__(self, callback, **k):
            time.sleep(open_delay)  # macOS holds the first open while it asks for the microphone permission
            self.cb, self.running, self.closed = callback, False, False
            streams.append(self)

        def start(self):
            self.running = True

            def feed():
                while self.running:
                    self.cb(np.full((800, 1), level, dtype="int16"), 800, None, None)
                    time.sleep(0.05)
            threading.Thread(target=feed, daemon=True).start()

        def stop(self):
            self.running = False

        def close(self):
            self.closed = True

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(InputStream=Stream))
    return streams


def test_a_slow_open_is_closed_not_left_running(monkeypatch, tmp_path):
    # The stream opened after record() gave up kept calling a freed callback: kibo serve died (SIGSEGV)
    monkeypatch.setattr(voice, "OPEN_TIMEOUT", 0.2)
    streams = _fake_sd(monkeypatch, open_delay=0.5, level=0)
    with pytest.raises(voice.MicError, match="no responde"):
        voice.record(tmp_path / "v.wav", out=io.StringIO())
    time.sleep(0.6)
    assert streams and not streams[0].running and streams[0].closed


def test_no_voice_says_so_and_closes(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "NO_SPEECH_GIVEUP", 0.5)
    streams = _fake_sd(monkeypatch, open_delay=0, level=0)
    with pytest.raises(voice.MicError, match="No llega ningún sonido"):
        voice.record(tmp_path / "v.wav", out=io.StringIO())
    assert streams[0].closed


def test_meter_ticks_and_finish_stops_like_enter(monkeypatch, tmp_path):
    _fake_sd(monkeypatch, open_delay=0, level=2000)  # someone speaking, never silent: only «finish» ends it
    ticks, finish = [], threading.Event()
    threading.Timer(2.0, finish.set).start()  # 1 s gave only 0.5 s of audio on GitHub's macOS runner: slow sleeps
    t0 = time.time()
    secs, spoke = voice.record(tmp_path / "v.wav", out=io.StringIO(), on_tick=lambda *a: ticks.append(a),
                               finish=finish)
    assert spoke and time.time() - t0 < 4 and secs > 0.5
    assert ticks and 0 < ticks[-1][0] <= 1 and ticks[-1][1] is True  # a 0-1 level and «te escucho»


def test_transcribe_punctuation_only_is_empty(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setattr(voice, "_debug", lambda line: None)
    monkeypatch.setattr(voice, "model_path", lambda: tmp_path)
    for out, want in ((".\n", ""), ("…\n", ""), ("Hola, Kibo.\n", "Hola, Kibo.")):
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
        assert voice.transcribe(tmp_path / "a.wav") == want
