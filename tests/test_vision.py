import subprocess

import pytest
from PIL import Image

from kibo import vision
from kibo.config import Profile

Q9 = Profile("diario", "mlx-community/Qwen3.5-9B-4bit", 5.5, 8192, "", label="Qwen3.5 9B")
Q4 = Profile("ligero", "mlx-community/Qwen3.5-4B-4bit", 4.2, 8192, "", label="Qwen3.5 4B")
GEMMA = Profile("foco", "mlx-community/gemma-4-26b-a4b-it-4bit", 14.5, 8192, "", label="Gemma 4 26B")


@pytest.fixture
def ram(monkeypatch):
    def setup(profiles, free, loaded=None):
        monkeypatch.setattr(vision, "PROFILES", {p.name: p for p in profiles})
        monkeypatch.setattr(vision.memory, "available_gb", lambda: free)
        monkeypatch.setattr(vision.server, "current", lambda: loaded)
        monkeypatch.setattr(vision, "SAFETY_GB", 1.0)
    return setup


def png(path, size):
    Image.new("RGB", size, "red").save(path)
    return path


def test_pick_largest_that_fits(ram):
    ram([Q9, GEMMA], 20.0)
    prof, note = vision.pick_profile()
    assert prof.model == Q9.model and prof.est_gb == pytest.approx(5.5 + vision.VISION_EXTRA_GB) and note == ""


def test_pick_falls_back_to_smaller(ram):
    ram([Q9, Q4], 6.0)
    prof, note = vision.pick_profile()
    assert prof.model == Q4.model and "RAM libre" in note


def test_pick_counts_loaded_model(ram):
    ram([Q9, Q4], 3.0, {"est_gb": 5.5})
    assert vision.pick_profile()[0].model == Q9.model


def test_pick_no_qwen_raises(ram):
    ram([GEMMA], 30.0)
    with pytest.raises(RuntimeError):
        vision.pick_profile()


def test_prepare_shrinks_long_side(tmp_path):
    out = vision.prepare(png(tmp_path / "big.png", (3000, 1500)), tmp_path / "out")
    assert out.suffix == ".jpg" and max(Image.open(out).size) == 1024


def test_prepare_keeps_small(tmp_path):
    out = vision.prepare(png(tmp_path / "small.png", (800, 600)), tmp_path / "out")
    assert out.suffix == ".jpg" and Image.open(out).size == (800, 600)


def test_prepare_heic(tmp_path):
    src = png(tmp_path / "in.png", (1200, 900))
    heic = tmp_path / "in.heic"
    if subprocess.run(["sips", "-s", "format", "heic", str(src), "--out", str(heic)],
                      capture_output=True).returncode or not heic.exists():
        pytest.skip("sips cannot write HEIC here")
    out = vision.prepare(heic, tmp_path / "out")
    assert Image.open(out).format == "JPEG" and max(Image.open(out).size) == 1024


def test_prepare_rejects_non_image(tmp_path):
    bad = tmp_path / "nota.jpg"
    bad.write_text("esto no es una foto")
    with pytest.raises(ValueError, match="nota.jpg"):
        vision.prepare(bad, tmp_path / "out")


class FakeAgent:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def run_sync(self, prompt, message_history=None):
        self.calls.append((prompt, message_history))
        if self.fail:
            raise RuntimeError("Metal OOM\nmore")
        return type("R", (), {"output": "Es un cuadrado rojo.", "all_messages": lambda s: []})()


@pytest.fixture
def turn(monkeypatch, rec_sink, tmp_path):
    from kibo import agent
    fake = FakeAgent()
    ensured, touched = [], []
    monkeypatch.setattr(agent, "_agent", lambda *a, **k: fake)
    monkeypatch.setattr(agent, "with_notes", lambda text, limit=4: text + " NOTAS")
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    monkeypatch.setattr(vision, "pick_profile", lambda: (Q9, ""))
    monkeypatch.setattr(vision.server, "ensure", lambda p, timeout=300, vision=False: ensured.append(vision))
    monkeypatch.setattr(vision.server, "touch", lambda busy=False: touched.append(busy))
    monkeypatch.setattr(vision.server, "current", lambda: None)
    monkeypatch.setattr(vision.router, "wants_web", lambda text: "")
    imgs = [png(tmp_path / "a.png", (300, 200)), png(tmp_path / "b.png", (300, 200))]
    return fake, ensured, touched, imgs, rec_sink


def test_answer_sends_images(turn):
    from pydantic_ai import BinaryContent
    from kibo.agent import Session
    fake, ensured, _, imgs, sink = turn
    s = Session()
    assert vision.answer("¿qué es esto?", imgs, s) == "Es un cuadrado rojo."
    prompt = fake.calls[0][0]
    assert isinstance(prompt[0], str) and len(prompt) == 3
    assert all(isinstance(b, BinaryContent) and b.media_type == "image/jpeg" for b in prompt[1:])
    assert ensured == [True]
    assert [c[0] for c in sink.calls].count("answer") == 1
    assert s.images == [str(p) for p in imgs] and s.turns[-1][0] == "¿qué es esto?"


def test_answer_adds_notes_unless_follow_up(turn):
    from kibo.agent import Session
    fake, _, _, imgs, _ = turn
    s = Session()
    vision.answer("¿qué es esto?", imgs[:1], s)
    vision.answer("¿y el fondo?", imgs[:1], s)
    assert "NOTAS" in fake.calls[0][0][0] and "NOTAS" not in fake.calls[1][0][0]


def test_answer_web_block(turn, monkeypatch):
    from kibo.agent import Session
    fake, _, _, imgs, sink = turn
    monkeypatch.setattr(vision.router, "wants_web", lambda text: "actual")
    monkeypatch.setattr(vision.delegate, "web_enabled", lambda: True)
    monkeypatch.setattr(vision.web, "context", lambda *a, **k: type("W", (), {"block": "WEB", "urls": ["u"]})())
    vision.answer("¿qué modelo de coche es y cuánto cuesta hoy?", imgs[:1], Session())
    assert "WEB" in fake.calls[0][0][0]
    assert next(c for c in sink.calls if c[0] == "answer")[2]["urls"] == ["u"]


def test_answer_error(turn):
    from kibo.agent import Session
    fake, _, touched, imgs, sink = turn
    fake.fail = True
    assert vision.answer("¿qué es?", imgs[:1], Session()) is None
    assert any(c[0] == "error" and "Metal OOM" in c[1][0] for c in sink.calls)
    assert touched[-1] is False


def test_answer_same_stem_images_both_sent(turn, tmp_path):
    from kibo.agent import Session
    fake, _, _, _, _ = turn
    a = png(tmp_path / "foto.png", (10, 10))
    Image.new("RGB", (10, 10), "blue").save(tmp_path / "foto.jpg")
    vision.answer("¿qué es?", [a, tmp_path / "foto.jpg"], Session())
    datas = [b.data for b in fake.calls[0][0][1:]]
    assert len(datas) == 2 and datas[0] != datas[1]


def test_stays_on_photo(monkeypatch):
    from kibo.agent import Session
    s = Session(turns=[("¿qué es esto?", "Una planta.")], images=["/x.jpg"])
    monkeypatch.setattr(vision.npu, "available", lambda: True)
    answers = {"¿cada cuánto se riega?": "ASK", "apunta eso en mi diario": "DO", "vale": "CHAT"}
    monkeypatch.setattr(vision.npu, "ask", lambda text, instr, timeout=60: next(
        v for k, v in answers.items() if k in text))
    assert vision.stays_on_photo("¿cada cuánto se riega?", s)
    assert not vision.stays_on_photo("apunta eso en mi diario", s)
    assert not vision.stays_on_photo("vale", s)
    assert not vision.stays_on_photo("crea una nota con esto", s)   # the router already knows: write-note
    assert not vision.stays_on_photo("/estado", s)
    assert not vision.stays_on_photo("¿y el fondo?", Session())      # no photo in this chat


def test_stays_on_photo_without_apple_model(monkeypatch):
    from kibo.agent import Session
    s = Session(turns=[("¿qué es esto?", "Una planta.")], images=["/x.jpg"])
    monkeypatch.setattr(vision.npu, "available", lambda: False)
    assert vision.stays_on_photo("¿y el fondo?", s)       # falls back to the follow-up words
    assert not vision.stays_on_photo("cuéntame qué proyectos tengo abiertos ahora mismo", s)


def test_answer_interrupt_after_busy_clears_busy(turn, monkeypatch):
    from kibo.agent import Session
    _, _, touched, imgs, _ = turn

    def touch(busy=False):
        touched.append(busy)
        if busy:
            raise KeyboardInterrupt  # Stop lands right after the server was marked busy
    monkeypatch.setattr(vision.server, "touch", touch)
    with pytest.raises(KeyboardInterrupt):
        vision.answer("¿qué es?", imgs[:1], Session())
    assert touched[-1] is False
