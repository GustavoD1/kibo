"""Voice input (phase 3): microphone → macOS's own recognizer (WhisperKit when it is missing) → Kibo.

- Speech-to-text runs on the Neural Engine, leaving the GPU and its memory to the LLM.
- Every dictation is saved once to raw/dictations/ (immutable afterwards) and logged in today's diary.
- "Nota/apunta/anota …" → only saved (ingested at night). Anything else → handled as a request.
- Audio is deleted after transcription; only the text is kept.
"""

from __future__ import annotations

import contextlib
import json
import queue
import re
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

from . import ui
from .config import TOOLS_DIR, STATE_DIR, VAULT

sys.path.insert(0, str(TOOLS_DIR))
from vaultlib import find_secret, now  # noqa: E402

WK_DIR = STATE_DIR / "whisperkit"
WK_MODEL = "large-v3-v20240930_turbo_632MB"
SAMPLE_RATE = 16_000
MAX_SECONDS = 300
NOTE_RE = re.compile(r"^\s*(nota|apunta|anota|apuntar|apúntame|toma nota)\b[\s,:.-]*", re.I)


def model_path() -> Path | None:
    hits = list(WK_DIR.glob(f"models/argmaxinc/whisperkit-coreml/openai_whisper-{WK_MODEL}"))
    return hits[0] if hits else None


class MicError(RuntimeError):
    """The microphone did not open or sends no audio (usually a macOS permission)."""


MIC_HELP = ("Revisa Ajustes del Sistema → Privacidad y seguridad → Micrófono y activa Kibo o tu app de terminal "
            "(Terminal, iTerm…). Después ciérrala y vuelve a abrirla.")
SILENCE_STOP = 3.0      # seconds of silence after speaking → stop (room to think mid-sentence)
NO_SPEECH_GIVEUP = 12   # seconds without any voice → give up
VOICED_TICKS = 4        # ticks above threshold (not necessarily consecutive, ~0.25 s) = someone is speaking
OPEN_TIMEOUT = 30       # the first open waits while macOS asks for the microphone permission


def threshold_for(floor: float) -> float:
    """Voice level above the room's noise. The old minimum of 250 missed the owner at 50 % input volume
    (his voice peaked at 114-179 over a floor of 9-18, voice-debug.log 2026-12-05)."""
    return min(max(floor * 4, 40.0), 1500.0)
DEBUG_LOG = STATE_DIR / "voice-debug.log"


def _debug(line: str) -> None:
    try:
        with open(DEBUG_LOG, "a") as f:
            f.write(f"{now().isoformat(timespec='seconds')} {line}\n")
    except OSError:
        pass


class Live:
    """The macOS recognizer (native/afm --listen) fed while the owner speaks. 2026-12-22: WhisperKit needed more
    than 110 s the first time after a macOS update and showed nothing meanwhile; this one answers in ~0.1 s."""

    def __init__(self, on_text=None):
        from .config import LANGUAGE, SETTINGS
        from .npu import AFM
        self.text, self._ok, self._on_text = "", False, on_text
        self._audio: queue.SimpleQueue = queue.SimpleQueue()  # the microphone's callback must never wait on a pipe
        lang = (SETTINGS.get("voice", {}) or {}).get("language", "auto")
        try:
            self._proc = subprocess.Popen([str(AFM), "--listen", LANGUAGE if lang == "auto" else lang],
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self._proc = None
            return
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        threading.Thread(target=self._write, daemon=True).start()

    def feed(self, pcm: bytes) -> None:
        self._audio.put(pcm)

    def _write(self) -> None:
        try:
            while pcm := self._audio.get():
                self._proc.stdin.write(pcm)
                self._proc.stdin.flush()
        except OSError:  # it left (no recognizer for this language): the recording goes on for WhisperKit
            pass
        finally:
            with contextlib.suppress(OSError):
                self._proc.stdin.close()

    def _read(self) -> None:
        for line in self._proc.stdout:
            try:
                got = json.loads(line)
                self._ok = self._ok or got.get("end") is True
                text = got.get("text")
            except (ValueError, AttributeError):  # an older helper answers something else: not a recognizer
                return
            if text is not None and text != self.text:
                self.text = text
                if self._on_text:
                    self._on_text(text)

    def close(self, timeout: float = 5) -> str | None:
        """The final text once the microphone is closed; None when this Mac could not do it."""
        if self._proc is None:
            return None
        self._audio.put(b"")
        self._reader.join(timeout)
        try:
            self._proc.wait(1 if self._ok else 0)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        return self.text.strip() if self._ok else None


def record(path: Path, out=sys.stdout, on_tick=None, finish: threading.Event | None = None,
           live: Live | None = None) -> tuple[float, bool]:
    """Record until Enter, ~1.8 s of silence after speaking, or Ctrl+C, with a live level meter.
    The app passes `on_tick(level 0-1, spoke, seconds)` for its own meter and `finish` (its «pulsa otra vez» = Enter).
    `live` gets the audio as it comes; words it recognizes count as speech, however low the voice.

    The threshold adapts to the room: the first 0.3 s set the noise floor. The meter shows the level relative
    to that threshold (green = voice). A select() loop watches for Enter, so the terminal never hangs.
    Levels are logged to .kibo/voice-debug.log to tune this on the owner's Mac.
    """
    import select
    import time

    import numpy as np
    import sounddevice as sd

    chunks: list = []
    levels: list[float] = []

    def cb(indata, frames, t, status):  # noqa: ARG001
        chunks.append(indata.copy())
        if live:
            live.feed(chunks[-1].tobytes())
        levels.append(float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))))  # RMS

    opened: dict = {}
    lock = threading.Lock()

    def _open():
        try:
            st = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", callback=cb, blocksize=800)
            st.start()
        except Exception as exc:  # noqa: BLE001
            opened["e"] = exc
            return
        with lock:
            if opened.get("gave_up"):  # record() already left: a stream left running crashed the process
                st.stop()
                st.close()
            else:
                opened["s"] = st

    out.write("  ◌ Abriendo el micrófono…")
    out.flush()
    th = threading.Thread(target=_open, daemon=True)
    th.start()
    t_open = time.time()
    th.join(OPEN_TIMEOUT)
    with lock:
        if "s" not in opened:
            opened["gave_up"] = True
    if "s" not in opened:
        _debug(f"open failed after {time.time() - t_open:.1f}s: {opened.get('e', 'timeout')}")
        out.write("\r\033[K")
        raise MicError(f"El micrófono no responde. {MIC_HELP}" if "e" not in opened else
                       f"No puedo abrir el micrófono ({opened['e']}). {MIC_HELP}")
    stream = opened["s"]
    open_s = time.time() - t_open
    time.sleep(0.3)
    floor = float(np.percentile(levels, 30)) if levels else 0.0
    threshold = threshold_for(floor)
    start, seen, voiced, spoke, last_voice, hist, peak = time.time(), len(levels), 0, False, None, [], 0.0
    bars = "▁▂▃▄▅▆▇█"
    words = ""
    try:
        while True:
            time.sleep(0.08)
            new = levels[seen:] or levels[-1:] or [0.0]
            seen = len(levels)
            lvl = max(new)
            peak = max(peak, lvl)
            now_ = time.time()
            if lvl > threshold:
                voiced += 1
                last_voice = now_
                if voiced >= VOICED_TICKS:
                    spoke = True
            if live and live.text != words:
                words, last_voice, spoke = live.text, now_, True
            ratio = lvl / threshold if threshold else 0
            bar = bars[min(len(bars) - 1, int(ratio * 3))]
            hist = (hist + [f"\033[32m{bar}\033[0m" if ratio >= 1 else f"\033[2m{bar}\033[0m"])[-16:]
            secs = now_ - start
            hint = "te escucho · me callo y lo envío solo" if spoke else "habla cuando quieras · Enter para parar"
            out.write(f"\r\033[K  \033[31m●\033[0m {secs:4.1f}s  {''.join(hist)}  \033[2m{hint}\033[0m")
            out.flush()
            if on_tick:
                on_tick(min(ratio, 3.0) / 3, spoke, secs)
            if finish is not None and finish.is_set():
                break
            if sys.stdin.isatty() and select.select([sys.stdin], [], [], 0)[0]:
                sys.stdin.readline()
                break
            if spoke and last_voice and now_ - last_voice > SILENCE_STOP and secs > 2.0:
                break
            if not spoke and secs > NO_SPEECH_GIVEUP:
                out.write("\r\033[K")
                raise MicError(("No llega ningún sonido del micrófono. " + MIC_HELP) if peak == 0 else
                               "No te he oído. Prueba a hablar más cerca del micrófono.")
            if secs > MAX_SECONDS:
                break
    finally:
        stream.stop()
        stream.close()
        out.write("\r\033[K")
        out.flush()
        try:
            with open(DEBUG_LOG, "a") as f:
                f.write(f"{now().isoformat(timespec='seconds')} floor={floor:.0f} threshold={threshold:.0f} "
                        f"peak={peak:.0f} voiced_ticks={voiced} spoke={spoke} open={open_s:.1f}s\n")
        except OSError:
            pass
    audio = np.concatenate(chunks) if chunks else np.zeros((0, 1), dtype="int16")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(audio.tobytes())
    return len(audio) / SAMPLE_RATE, spoke or voiced >= 1


def transcribe(path: Path, language: str | None = None) -> str:
    """Whisper large-v3 turbo on the Neural Engine via WhisperKit (downloads ~630 MB the first time).
    The language is detected from the audio unless [voice] language in kibo.toml fixes one ("es", "en"…)."""
    from .config import SETTINGS
    language = language or (SETTINGS.get("voice", {}) or {}).get("language", "auto")
    args = ["whisperkit-cli", "transcribe", "--audio-path", str(path), "--without-timestamps", "--skip-special-tokens"]
    if language and language != "auto":
        args += ["--language", language]
    mp = model_path()
    args += (["--model-path", str(mp)] if mp else
             ["--model-prefix", "openai", "--model", WK_MODEL, "--download-model-path", str(WK_DIR),
              "--download-tokenizer-path", str(WK_DIR)])
    import time
    t0 = time.time()
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        _debug(f"transcribe failed: {exc}")
        raise RuntimeError(f"No he podido transcribir: {exc}") from None
    lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
    _debug(f"transcribe rc={proc.returncode} {time.time() - t0:.1f}s chars={len(lines[-1]) if lines else 0}"
           + (f" stderr={proc.stderr.strip()[-200:]!r}" if proc.returncode or not lines else ""))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip()[-300:] or "whisperkit failed")
    text = lines[-1] if lines else ""
    return text if any(c.isalnum() for c in text) else ""  # silence comes back as «.» or «…»


def hear(status, out=sys.stdout, on_tick=None, finish: threading.Event | None = None, on_text=None) -> str:
    """Record and transcribe: "" when nothing was said. `status(text)` shows what it is doing if that takes a while."""
    with tempfile.TemporaryDirectory() as tmp:
        wav, live = Path(tmp) / "kibo.wav", Live(on_text)
        text = None
        try:
            secs, spoke = record(wav, out, on_tick, finish, live)
        finally:
            text = live.close()
        if text is not None:
            _debug(f"live chars={len(text)}")
            return text
        if secs < 0.5 or not spoke:  # Whisper invents words from silence ("Te amo.", "Gracias.")
            return ""
        ui.check_cancel()  # record() may swallow the interrupt, and this can take minutes
        with status("Transcribiendo… (la primera vez puede tardar un par de minutos)"):
            text = transcribe(wav)
        return "" if is_hallucination(text) else text


def save_dictation(text: str, kind: str) -> str:
    """Write the transcript once to raw/dictations/ (the voice tool's folder; immutable afterwards)."""
    if find_secret(text):
        raise ValueError("the dictation looks like it contains a secret; not saved")
    ts = now()
    rel = f"raw/dictations/{ts.strftime('%Y-%m-%d-%H%M%S')}.md"
    path = VAULT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\ntype: dictation\nkind: {kind}\ncreated: {ts.isoformat(timespec='seconds')}\n"
                    f"source: voice\n---\n\n{text.strip()}\n", encoding="utf-8")
    return rel


PIPER_DIR = STATE_DIR / "piper"
# Native male voices per language (Piper, local, CPU, ~0.2 s to synthesize a paragraph).
VOICES = {
    "es": "es/es_ES/davefx/medium/es_ES-davefx-medium.onnx",   # Spain, male, clear
    "en": "en/en_US/ryan/medium/en_US-ryan-medium.onnx",       # English, male
}
LENGTH_SCALE = 1.08                # a little slower and calmer, like a ninja would talk
FALLBACK_VOICE = "Mónica"          # macOS voice if Piper is unavailable
_speaking: subprocess.Popen | None = None
_voices: dict = {}
_gen = 0  # bumped by every stop: a voice still being synthesized when the owner switches it off never starts

def language(text: str) -> str:
    from . import lang
    return lang.detect(text) or lang.current


# English words inside Spanish answers («revisa el workflow de GitHub»): Piper's Spanish voice would read them
# letter by letter. They get English phonemes (espeak en-us), adapted to the sounds the Spanish voice learned,
# and go to Piper as [[ raw phonemes ]]. Extra words: [voice] english = [...] / spanish = [...] in kibo.toml.
EN_TERMS = set("""
the workflow workflows prompt prompts feedback github chatgpt claude obsidian skill skills commit commits push
pull request requests review weekly daily script scripts software hardware online offline email mail link links
download upload update updates deploy debug bug bugs framework frontend backend startup meeting meetings team
manager marketing podcast streaming youtube google apple microsoft windows iphone ipad macbook chrome safari
notion slack cloud code core codex openai plugin plugins dashboard template templates notebook laptop smartphone
bluetooth password login logout coach coaching performance timeline checklist briefing backup backups tool
tools file files folder folders vault markdown issue issues branch merge pipeline release releases feature
features cluster docker python javascript typescript react linux ubuntu
""".split())
EN_LOOK = re.compile(r"w|th|ck|ght|^sh|sh$|ing$|tion$|[bcdfghjklmnpqrstvxz]y$")
CAMEL = re.compile(r"[a-z][A-Z]")
WORD_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ'’-]*")
# English sounds the Spanish voice never heard → the closest Spanish ones (longest first).
EN_TO_ES = [("oʊ", "ou"), ("əʊ", "ou"), ("eɪ", "ei"), ("aɪ", "ai"), ("aʊ", "au"), ("ɔɪ", "oi"), ("ɜː", "eɾ"),
            ("ɑː", "a"), ("ɔː", "o"), ("iː", "i"), ("uː", "u"), ("dʒ", "ʝ"), ("ɚ", "eɾ"), ("ɝ", "eɾ"), ("ɹ", "ɾ"),
            ("ɜ", "eɾ"), ("ʌ", "a"), ("æ", "a"), ("ɐ", "a"), ("ɑ", "a"), ("ɒ", "o"), ("ɔ", "o"), ("ə", "e"),
            ("ᵻ", "i"), ("ʊ", "u"), ("h", "x"), ("z", "s"), ("v", "b"), ("ʒ", "ʝ"), ("ɫ", "l"), ("ɾ̃", "ɾ")]
ES_SOUNDS = set("adefijklmnoprstuwxbðŋɛɡɣɪɲɾʃʎʝθβː ˈˌ")
_en_cache: dict[str, str] = {}


def _extra_words(key: str) -> set[str]:
    from .config import SETTINGS
    return {w.lower() for w in (SETTINGS.get("voice", {}) or {}).get(key, [])}


def is_english_word(word: str) -> bool:
    lw = word.lower()
    if lw in _extra_words("spanish") or re.search(r"[áéíóúñü]", lw) or len(lw) < 2:
        return False
    return lw in EN_TERMS or lw in _extra_words("english") or bool(EN_LOOK.search(lw) or CAMEL.search(word))


def english_phonemes(word: str, voice) -> str:
    """English pronunciation of one word, in sounds the Spanish voice knows."""
    if word not in _en_cache:
        from piper.voice import EspeakPhonemizer
        ph = "".join(sum(EspeakPhonemizer(voice.espeak_data_dir).phonemize("en-us", word), []))
        for a, b in EN_TO_ES:
            ph = ph.replace(a, b)
        _en_cache[word] = "".join(c for c in ph if c in ES_SOUNDS).strip()
    return _en_cache[word]


def anglicize(text: str, voice) -> str:
    """Spanish text with its English words replaced by [[ phonemes ]] for Piper."""
    def one(m: re.Match) -> str:
        w = m.group(0)
        if not is_english_word(w):
            return w
        try:
            ph = english_phonemes(w, voice)
        except Exception:  # noqa: BLE001 - espeak unavailable: read it as written
            return w
        return f"[[ {ph} ]]" if ph else w
    return WORD_RE.sub(one, text)


def speech_text(text: str) -> str:
    """What is worth hearing: no citations, markup, code or Kibo's own notes."""
    t = re.sub(r"```.*?```", "", text, flags=re.S)
    t = "\n".join(l for l in t.splitlines() if not l.startswith("[kibo]"))
    t = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", t)
    t = re.sub(r"\[\[[^\]]+\]\]", "", t)
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", "", t)
    t = re.sub(r"[*_`#>|«»]", "", t)
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.M)
    return re.sub(r"\s+", " ", t).strip()[:900]


def wait_speaking() -> None:
    """Block until the voice ends; Ctrl+C cuts it (used by one-shot kibo --hablar)."""
    try:
        if _speaking:
            _speaking.wait()
    except KeyboardInterrupt:
        stop_speaking()


def busy() -> bool:
    """The voice is playing. shortcut: False while Piper is still synthesizing (a second or two), so a second
    press then starts it again instead of stopping; track synthesis too if that bothers."""
    return _speaking is not None and _speaking.poll() is None


def stop_speaking() -> None:
    global _speaking, _gen
    _gen += 1
    if _speaking and _speaking.poll() is None:
        _speaking.terminate()
    _speaking = None


def _voice(lang: str):
    from piper import PiperVoice
    rel = VOICES.get(lang, VOICES["es"])
    if rel not in _voices:
        _voices[rel] = PiperVoice.load(str(PIPER_DIR / rel))
    return _voices[rel]


def speak(text: str) -> None:
    """Read aloud in the background with a native male voice in the answer's language. stop_speaking() cuts it."""
    global _speaking
    stop_speaking()
    gen = _gen
    words = speech_text(text)
    if not words:
        return
    out = STATE_DIR / "speech.wav"
    try:
        from piper import SynthesisConfig
        with wave.open(str(out), "wb") as w:
            lang = language(words)
            voice = _voice(lang)
            if lang == "es":
                words = anglicize(words, voice)
            voice.synthesize_wav(words, w, syn_config=SynthesisConfig(length_scale=LENGTH_SCALE))
        cmd = ["afplay", str(out)]
    except Exception:  # noqa: BLE001 - Piper missing: macOS voice
        cmd = ["say", "-v", FALLBACK_VOICE, speech_text(text)]
    if gen != _gen:  # switched off (or another answer started) while synthesizing
        return
    _speaking = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# What Whisper "hears" in silence or short noises (it was trained on subtitled videos).
HALLUCINATIONS = {"gracias", "gracias por ver", "gracias por ver el video", "gracias por ver el vídeo", "te amo",
                  "subtítulos realizados por la comunidad de amara.org", "suscríbete", "música", "hola", "adiós",
                  "chao", "bye", "thank you", "you", "eh", "mmm", "ah"}


def is_hallucination(text: str) -> bool:
    t = re.sub(r"[¡!¿?.,…\s]+", " ", text.lower()).strip()
    return not t or t in HALLUCINATIONS or len(t) < 3


def flush_input() -> None:
    """Drop keys pressed while recording, so they do not leak into the next prompt."""
    try:
        import termios
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:  # noqa: BLE001
        pass


def classify(text: str) -> str:
    return "note" if NOTE_RE.match(text) else "request"


def capture(status) -> str | None:
    """A dictation in the terminal: what was said, or None."""
    return hear(status) or None
