from __future__ import annotations

import os
import stat
from pathlib import Path

from sociallens import config


def test_data_dir_in_source_checkout():
    assert config.default_data_dir() == config.REPO_DIR / "data"


def test_data_dir_when_installed_as_package(tmp_path, monkeypatch):
    # installed: sociallens/ sits in site-packages, no pyproject.toml / extension/ next to it
    monkeypatch.setattr(config, "BACKEND_DIR", tmp_path / "site-packages")
    monkeypatch.setattr(config, "REPO_DIR", tmp_path)
    assert config.default_data_dir() == Path.home() / ".sociallens"


def test_data_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path / "d"))
    assert config.Settings().data_dir == tmp_path / "d"


def test_token_file_permissions_0600(tmp_path):
    if os.name != "posix":
        return
    s = config.Settings(data_dir=tmp_path / "d")
    tok1 = s.load_or_create_token()
    assert stat.S_IMODE(s.token_path.stat().st_mode) == 0o600
    os.chmod(s.token_path, 0o644)
    tok2 = s.load_or_create_token()
    assert tok2 == tok1
    assert stat.S_IMODE(s.token_path.stat().st_mode) == 0o600
