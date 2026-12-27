"""User-facing skill discovery and examples work without a server, accounts or external data."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import Mock

import pytest

from sociallens import agent_service, cli, skill_catalog

ROOT = Path(__file__).resolve().parents[2]
NAMES = {"comment-insights", "platform-drafts", "sociallens-topics", "sociallens-tracking", "sociallens-library"}


def test_skill_examples_use_only_reviewed_bundled_files(monkeypatch, capsys):
    monkeypatch.setattr(agent_service, "ensure_running", Mock(side_effect=AssertionError("unexpected startup")))
    monkeypatch.setattr(cli, "_api", Mock(side_effect=AssertionError("unexpected service request")))
    for language in ("zh", "en"):
        assert cli.main(["skill", "list", "--lang", language]) == 0
        skills = json.loads(capsys.readouterr().out)["data"]["skills"]
        assert {s["name"] for s in skills} == NAMES and len(skills) == len(NAMES)
        assert all(s["title"] and s["name"] in s["prompt"] for s in skills)
        for name in sorted(NAMES):
            assert cli.main(["skill", "demo", name, "--lang", language]) == 0
            data = json.loads(capsys.readouterr().out)["data"]
            assert data["skill"] == name and data["synthetic"] is True and data["task"]
            assert data["material"] == json.loads((ROOT / "skills" / name / "examples/demo.json").read_text(encoding="utf-8"))
            assert "xsec_token" not in str(data)
    for invalid in ["../other", "platform-drafts/SKILL.md", "no-such-skill"]:
        assert cli.main(["skill", "demo", invalid]) == 1
        error = json.loads(capsys.readouterr().out)["error"]
        assert error["code"] == "invalid_skill" and invalid not in str(error)


def test_all_skills_can_be_copied_verified_and_removed_in_openclaw(tmp_path, capsys):
    flags = ["--target", "openclaw", "--home", str(tmp_path)]
    assert cli.main(["skill", "link", "--copy", *flags]) == 0
    capsys.readouterr()
    assert cli.main(["skill", "status", *flags]) == 0
    items = json.loads(capsys.readouterr().out)["data"]["items"]
    assert {i["skill"] for i in items if i["state"] == "copied"} == NAMES
    for name in NAMES:
        dest = tmp_path / ".openclaw/skills" / name
        assert (dest / "examples/demo.json").is_file()
        assert (dest / "agents/openai.yaml").is_file()
    assert cli.main(["skill", "unlink", *flags]) == 0
    assert not any((tmp_path / ".openclaw/skills").iterdir())


def test_codex_skill_target_respects_explicit_home_and_avoids_duplicates(tmp_path, monkeypatch, capsys):
    conflicting = tmp_path / "other"
    home = tmp_path / "profile"
    monkeypatch.setenv("CODEX_HOME", str(conflicting))
    flags = ["--target", "codex", "--home", str(home)]
    assert cli.main(["skill", "link", "--copy", *flags]) == 0
    assert not conflicting.exists()
    assert {p.name for p in (home / ".codex/skills").iterdir()} == NAMES
    assert cli.main(["skill", "link", "--copy", "--home", str(home), "--target", "all"]) == 0
    assert not (home / ".agents/skills").exists()
    capsys.readouterr()
    assert cli.main(["skill", "status", *flags]) == 0
    assert len(json.loads(capsys.readouterr().out)["data"]["items"]) == 5
    assert cli.main(["skill", "unlink", *flags]) == 0
    assert not any((home / ".codex/skills").iterdir())


def test_catalog_refuses_invalid_names(tmp_path):
    fake = tmp_path / "unrelated"
    fake.mkdir()
    (fake / "SKILL.md").write_text("unrelated")
    (tmp_path / "catalog.json").write_text('{"untrusted": {"name": "../outside"}}')
    with pytest.raises(ValueError):
        skill_catalog.catalog(tmp_path)


def test_only_complete_catalogued_skills_are_installed(tmp_path, monkeypatch, capsys):
    src = tmp_path / "_skills"
    shutil.copytree(ROOT / "skills", src)
    monkeypatch.setattr(skill_catalog, "source_dir", lambda: src)
    extra = src / "unreviewed"
    extra.mkdir()
    (extra / "SKILL.md").write_text("not bundled")
    flags = ["--home", str(tmp_path / "profile"), "--target", "agents"]
    assert cli.main(["skill", "status", *flags]) == 0
    assert {r["skill"] for r in json.loads(capsys.readouterr().out)["data"]["items"]} == NAMES
    (src / "sociallens-tracking/examples/demo.json").unlink()
    assert cli.main(["skill", "link", *flags]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "skills_missing"
    assert not (tmp_path / "profile").exists()
    (src / "catalog.json").unlink()
    assert cli.main(["skill", "link", *flags]) == 1
    capsys.readouterr()
    assert cli.main(["skill", "list"]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "skills_missing"
    assert not (tmp_path / "profile").exists()


def test_broken_skill_catalog_does_not_block_stopping_the_service(monkeypatch, tmp_path, capsys):
    (tmp_path / "catalog.json").write_text("invalid JSON")
    monkeypatch.setattr(skill_catalog, "source_dir", lambda: tmp_path)
    monkeypatch.setattr(agent_service, "stop", lambda port: {"state": "offline"})
    assert cli.main(["agent", "stop"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["server"]["state"] == "offline"
