import kibo
import subprocess

import pytest
from fastapi.testclient import TestClient

from kibo import config, ui
from kibo.app import api, update

H = {"Authorization": "Bearer tok"}


class FakeRunner:
    def settings(self, model=None, speak=None, details=None, chat=None):
        return dict(ui.settings)

    def stop(self):
        pass

    def join(self, timeout):
        pass


@pytest.fixture
def client():
    return TestClient(api.create_app("tok", FakeRunner()))


def test_get_settings(client):
    j = client.get("/api/settings", headers=H).json()
    assert isinstance(j["model"], str) and all(isinstance(j[k], bool) for k in ("speak", "details", "web"))


def test_web_toggle_writes_toml(client, monkeypatch, tmp_path):
    f = tmp_path / "kibo.toml"
    monkeypatch.setattr(config, "SETTINGS_FILE", f)
    monkeypatch.setattr(config, "WEB_ANSWERS", True)
    f.write_text("# mine\n[web]\nenabled = true\n[other]\nenabled = 1\n")
    assert client.post("/api/settings", headers=H, json={"web": False}).status_code == 200
    assert f.read_text() == "# mine\n[web]\nenabled = false\n[other]\nenabled = 1\n"
    assert config.WEB_ANSWERS is False
    f.write_text("# mine\nx = 1\n")
    update.write_web(True, f)
    assert f.read_text() == "# mine\nx = 1\n\n[web]\nenabled = true\n"


def test_version_newer(client, monkeypatch):
    monkeypatch.setattr(api, "_editable", lambda: False)
    monkeypatch.setattr(update, "latest", lambda: "9.9.9")
    assert client.get("/api/version", headers=H).json()["newer"] is True
    monkeypatch.setattr(update, "latest", kibo.version)
    assert client.get("/api/version", headers=H).json()["newer"] is False


def test_version_offline(client, monkeypatch):
    def boom():
        raise RuntimeError("No he podido consultar GitHub: x")
    monkeypatch.setattr(api, "_editable", lambda: False)
    monkeypatch.setattr(update, "latest", boom)
    r = client.get("/api/version", headers=H)
    assert r.status_code == 200 and r.json()["latest"] is None and "GitHub" in r.json()["error"]


def test_version_dev_still_checks_github(client, monkeypatch):
    """2026-12-05: the development copy had no way to see that a newer release was out."""
    monkeypatch.setattr(api, "_editable", lambda: True)
    monkeypatch.setattr(update, "latest", lambda: "9.9.9")
    j = client.get("/api/version", headers=H).json()
    assert j["dev"] is True and j["newer"] is True


def test_update_runs_uv(client, monkeypatch):
    seen = []
    monkeypatch.setattr(api, "_editable", lambda: False)
    monkeypatch.setattr(api.shutil, "which", lambda n: "/x/uv")
    monkeypatch.setattr(api.subprocess, "run", lambda cmd, **kw: seen.append((cmd, kw)) or
                        subprocess.CompletedProcess(cmd, 0, "done", ""))
    r = client.post("/api/update", headers=H, json={"version": "0.3.0"})
    assert r.json() == {"ok": True, "message": "done"}
    assert seen[0][0] == ["/x/uv", "tool", "install", "--python", "3.13", "--force",
                          "https://github.com/GustavoD1/kibo/releases/download/v0.3.0/kibo-0.3.0-py3-none-any.whl"]
    assert seen[0][1]["timeout"] == 600


def test_update_refuses_bad_version_and_dev(client, monkeypatch):
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: pytest.fail("ran uv"))
    monkeypatch.setattr(api, "_editable", lambda: False)
    for v in ("1.2", "1.2.3;rm"):
        assert client.post("/api/update", headers=H, json={"version": v}).status_code == 400
    monkeypatch.setattr(api, "_editable", lambda: True)
    assert client.post("/api/update", headers=H, json={"version": "1.2.3"}).status_code == 400


def test_write_web_keeps_trailing_comment(tmp_path):
    f = tmp_path / "kibo.toml"
    f.write_text('[web]\nenabled = true   # owner decision 2026-12-03 (AGENTS.md "Web answers")\n')
    update.write_web(False, f)
    assert f.read_text() == '[web]\nenabled = false   # owner decision 2026-12-03 (AGENTS.md "Web answers")\n'


def test_write_web_indented_key_only_in_web(tmp_path):
    f = tmp_path / "kibo.toml"
    f.write_text("[web]\n  max = 3\n  enabled = false\n[web.extra]\nenabled = false\n")
    update.write_web(True, f)
    assert f.read_text() == "[web]\n  max = 3\n  enabled = true\n[web.extra]\nenabled = false\n"


def test_write_web_refuses_invalid_result(tmp_path):
    f = tmp_path / "kibo.toml"
    before = "[web]\nenabled = true\nenabled = true\n"  # already broken: a duplicate key
    f.write_text(before)
    with pytest.raises(ValueError, match="kibo.toml"):
        update.write_web(False, f)
    assert f.read_text() == before
    assert [p.name for p in tmp_path.iterdir()] == ["kibo.toml"]
