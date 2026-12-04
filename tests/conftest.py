"""Tests run against a throwaway vault made from the template, never the owner's vault."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_VAULT = Path(tempfile.mkdtemp(prefix="kibo-test-vault-"))
shutil.copytree(ROOT / "kibo" / "template", _VAULT, dirs_exist_ok=True)
(_VAULT / "kibo.toml").write_text("""
language = "es"
[models.diario]
model = "mlx-community/Qwen3.5-9B-4bit"
est_gb = 5.5
[executors.claude]
kind = "claude-code"
label = "Claude"
aliases = ["claude"]
[executors.chatgpt]
kind = "manual"
label = "ChatGPT"
aliases = ["chatgpt", "chat gpt", "gpt"]
""", encoding="utf-8")
os.environ["KIBO_VAULT"] = str(_VAULT)
os.environ.setdefault("HF_HUB_OFFLINE", "1")
sys.path.insert(0, str(ROOT))


import pytest  # noqa: E402


@pytest.fixture
def django(tmp_path, monkeypatch):
    """The sample folder (tests/sample.py): exercise statements and a zipped solution."""
    from sample import make
    tmp_path = make(tmp_path, "")
    from kibo import agent, core, npu
    monkeypatch.setattr(npu, "available", lambda: False)  # deterministic: no on-device model in tests
    ws = core.Workspace(tmp_path.resolve())
    return agent.Session(folder=core.Folder(ws, "overview"))




@pytest.fixture(autouse=True)
def _no_on_device_model(monkeypatch):
    """Fast tests are deterministic: the Apple on-device model is off (tests/live_smoke.py uses it)."""
    from kibo import npu, router
    monkeypatch.setattr(npu, "available", lambda: False)
    router.wants_web.cache_clear()


@pytest.fixture(autouse=True)
def _no_embedding_model(monkeypatch):
    """Fast tests never load the embedding model (CI has no model cache): zero vectors, so no vault hits."""
    import numpy as np
    from kibo import delegate  # noqa: F401 (puts the vault tools on sys.path)
    import index
    monkeypatch.setattr(index, "embed", lambda texts, batch=16: np.zeros((len(texts), 768), np.float32))
