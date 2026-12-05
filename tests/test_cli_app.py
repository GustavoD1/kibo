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
    monkeypatch.setattr(cli, "install_app", lambda v: None)  # declined or no release
    seen = {}
    monkeypatch.setattr(cli, "serve", lambda args, open_browser=False: seen.update(args=args, browser=open_browser) or 0)
    assert cli.app(["--port", "0"]) == 0
    assert seen == {"args": ["--port", "0"], "browser": True}
    assert "navegador" in capsys.readouterr().out


def _no_download(*a):
    raise AssertionError("must not download")


def test_install_app_declined_downloads_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "APP_PATHS", (tmp_path / "a" / "Kibo.app", tmp_path / "b" / "Kibo.app"))
    monkeypatch.setattr("builtins.input", lambda _: "n")
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlretrieve", _no_download)
    assert cli.install_app("0.3.0") is None


def test_install_app_without_release_says_so(tmp_path, monkeypatch, capsys):
    import urllib.error
    import urllib.request
    monkeypatch.setattr(cli, "APP_PATHS", (tmp_path / "a" / "Kibo.app", tmp_path / "b" / "Kibo.app"))
    monkeypatch.setattr("builtins.input", lambda _: "s")

    def missing(url, dest):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    monkeypatch.setattr(urllib.request, "urlretrieve", missing)
    assert cli.install_app("0.3.0") is None
    assert "releases/download/v0.3.0/Kibo_0.3.0_aarch64.dmg" in capsys.readouterr().out


def test_install_app_copies_the_bundle_from_the_dmg(tmp_path, monkeypatch):
    import urllib.request
    dest = tmp_path / "Applications" / "Kibo.app"
    monkeypatch.setattr(cli, "APP_PATHS", (tmp_path / "System" / "Kibo.app", dest))
    monkeypatch.setattr("builtins.input", lambda _: "sí")
    got = {}
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda url, path: got.update(url=url) or Path(path).write_bytes(b"dmg"))
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda cmd, **_: calls.append(cmd) or type("R", (), {"returncode": 0})())
    assert cli.install_app("0.3.0") == dest
    assert got["url"] == "https://github.com/GustavoD1/kibo/releases/download/v0.3.0/Kibo_0.3.0_aarch64.dmg"
    assert [c[:2] for c in calls] == [["hdiutil", "attach"], ["ditto", calls[1][1]], ["hdiutil", "detach"]]
    assert calls[0][2:5] == ["-nobrowse", "-readonly", "-mountpoint"]
    assert calls[1][1].endswith("/mnt/Kibo.app") and calls[1][2] == str(dest)


def test_shell_version_matches_package():
    py = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    conf = json.loads((ROOT / "app/src-tauri/tauri.conf.json").read_text())["version"]
    cargo = tomllib.loads((ROOT / "app/src-tauri/Cargo.toml").read_text())["package"]["version"]
    assert conf == cargo == py


def test_serve_stops_when_its_parent_is_gone():
    parents = iter([4242, 4242, 1])  # the app dies and launchd adopts us
    stopped = []
    cli.exit_with_parent(4242, interval=0, getppid=lambda: next(parents), stop=lambda: stopped.append(True))
    assert stopped == [True]
