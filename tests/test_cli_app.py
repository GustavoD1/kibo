"""`kibo app`: opens Kibo.app when installed, else serves the interface in the browser."""

import json
import tomllib
from pathlib import Path

from kibo import cli

ROOT = Path(__file__).resolve().parent.parent


def test_app_opens_installed_app(tmp_path, monkeypatch):
    bundle = tmp_path / "Kibo.app"
    bundle.mkdir()
    monkeypatch.setattr(cli, "APP_PATHS", (tmp_path / "missing.app", bundle))
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda cmd, **_: calls.append(cmd) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(cli, "serve", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not serve")))
    assert cli.app([]) == 0
    assert calls == [["open", str(bundle)]]


def test_app_without_bundle_serves_in_browser(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "APP_PATHS", (tmp_path / "Kibo.app",))
    seen = {}
    monkeypatch.setattr(cli, "serve", lambda args, open_browser=False: seen.update(args=args, browser=open_browser) or 0)
    assert cli.app(["--port", "0"]) == 0
    assert seen == {"args": ["--port", "0"], "browser": True}
    assert "navegador" in capsys.readouterr().out


def test_shell_version_matches_package():
    py = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    conf = json.loads((ROOT / "app/src-tauri/tauri.conf.json").read_text())["version"]
    cargo = tomllib.loads((ROOT / "app/src-tauri/Cargo.toml").read_text())["package"]["version"]
    assert conf == cargo == py
