"""Microphone recording: the owner's real levels (voice-debug.log, 2026-12-05) and a slow first open."""

import contextlib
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


HELPER = """#!/bin/sh
[ "$KIBO_FAKE" = none ] && exit 3
[ "$KIBO_FAKE" = old ] && { cat >/dev/null; echo "Hola, soy un modelo antiguo"; exit 0; }
head -c 1600 >/dev/null; echo '{"text": "hola"}'
cat >/dev/null; echo '{"text": "hola Kibo"}'; echo '{"end": true}'
"""


@pytest.fixture
def helper(monkeypatch, tmp_path):
    from kibo import npu
    afm = tmp_path / "afm"
    afm.write_text(HELPER)
    afm.chmod(0o755)
    monkeypatch.setattr(npu, "AFM", afm)
    monkeypatch.setattr(voice, "_debug", lambda line: None)
    return lambda mode: monkeypatch.setenv("KIBO_FAKE", mode)


def _hear(monkeypatch, level=2000):
    _fake_sd(monkeypatch, open_delay=0, level=level)
    finish, seen, waits = threading.Event(), [], []

    @contextlib.contextmanager
    def status(text):
        waits.append(text)
        yield
    threading.Timer(1.5, finish.set).start()
    return voice.hear(status, io.StringIO(), finish=finish, on_text=seen.append), seen, waits


def test_dictation_writes_while_you_speak_without_whisper(monkeypatch, helper):
    # 2026-12-22: «me pongo a hablar y no me transcribe nada»: WhisperKit took > 110 s to get ready, in silence
    helper("live")
    monkeypatch.setattr(voice, "transcribe", lambda p: pytest.fail("WhisperKit is only the fallback"))
    assert _hear(monkeypatch) == ("hola Kibo", ["hola", "hola Kibo"], [])


def test_a_low_voice_the_recognizer_understands_counts_as_speech(monkeypatch, helper):
    helper("live")
    assert _hear(monkeypatch, level=5)[0] == "hola Kibo"  # under the meter's threshold


@pytest.mark.parametrize("mode", ["none", "old"])
def test_without_the_recognizer_whisper_does_it_and_says_so(monkeypatch, helper, mode):
    helper(mode)
    monkeypatch.setattr(voice, "transcribe", lambda p: "apunta esto")
    text, seen, waits = _hear(monkeypatch)
    assert (text, seen) == ("apunta esto", []) and "puede tardar" in waits[0]


def test_an_update_builds_the_helper_again_once(tmp_path, monkeypatch):
    """2026-12-22: only `kibo setup` built it, so whoever updated kept a helper that could not listen."""
    from kibo import npu
    swiftc = tmp_path / "swiftc"
    swiftc.write_text('#!/bin/sh\necho x >> "$0.calls"\n[ -e "$0.fail" ] && exit 1\nfor o; do :; done; echo new > "$o"\n')
    swiftc.chmod(0o755)
    calls = lambda: len((tmp_path / "swiftc.calls").read_text().split()) if (tmp_path / "swiftc.calls").exists() else 0  # noqa: E731
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    monkeypatch.setattr(npu.sys, "platform", "darwin")
    monkeypatch.setattr(npu, "AFM", tmp_path / "bin" / "afm")
    npu.refresh()
    assert calls() == 0  # never had it: nothing is installed behind the owner's back
    npu.AFM.parent.mkdir()
    npu.AFM.write_text("old")
    npu.refresh()
    npu.refresh()
    assert npu.AFM.read_text() == "new\n" and calls() == 1
    npu.AFM.with_name("afm.source").write_text("another version")
    npu.AFM.write_text("works")
    (tmp_path / "swiftc.fail").touch()
    npu.refresh()
    npu.refresh()
    assert npu.AFM.read_text() == "works" and calls() == 2  # it did not compile: the old one stays
