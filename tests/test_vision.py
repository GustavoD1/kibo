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
