"""kibo init points Kibo at the new vault only when that moves it off nothing (2026-12-05: a test vault made with
KIBO_VAULT set repointed the owner's Kibo.app to a temporary folder)."""

import pytest

from kibo import cli
from kibo.vaulttools import vaultpath


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(vaultpath, "CONFIG_FILE", tmp_path / "config.toml")
    monkeypatch.delenv("KIBO_VAULT", raising=False)
    return tmp_path / "config.toml"


def _vault(p):
    (p / "sistema").mkdir(parents=True)
    (p / "AGENTS.md").write_text("x")
    return p


def test_a_first_vault_is_remembered(cfg, tmp_path):
    assert cli.init([str(tmp_path / "nuevo")]) == 0
    assert vaultpath.user_config()["vault"] == str((tmp_path / "nuevo").resolve())


def test_another_existing_vault_stays(cfg, tmp_path, capsys):
    mine = _vault(tmp_path / "mio")
    cfg.write_text(f'vault = "{mine}"\nother = 1\n')
    assert cli.init([str(tmp_path / "prueba")]) == 0
    assert cfg.read_text() == f'vault = "{mine}"\nother = 1\n' and "sigue usando" in capsys.readouterr().out


def test_kibo_vault_set_never_touches_the_config(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("KIBO_VAULT", str(tmp_path / "prueba"))
    assert cli.init([str(tmp_path / "prueba")]) == 0
    assert not cfg.exists()


def test_a_configured_vault_that_is_gone_is_replaced(cfg, tmp_path):
    cfg.write_text(f'vault = "{tmp_path / "borrado"}"\n')
    new = _vault(tmp_path / "otro")
    assert cli.init([str(new)]) == 0  # «ya es un vault: lo uso tal cual»
    assert vaultpath.user_config()["vault"] == str(new.resolve())
