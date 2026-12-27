"""Agent setup operates on a single selected client and never echoes arbitrary CLI output."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from sociallens import __version__, agent, agent_clients as clients, agent_service, cli


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for variable in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPENCLAW_HOME", "OPENCLAW_STATE_DIR"):
        monkeypatch.delenv(variable, raising=False)
    skill = tmp_path / "bundled" / "sample"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("test", encoding="utf-8")
    (skill / "agents").mkdir()
    (skill / "agents/openai.yaml").write_text("interface: {}")
    (skill / "examples").mkdir()
    (skill / "examples/demo.json").write_text('{"task": "practice"}')
    labels = {"title": "sample", "prompt": "use sample", "demo": "try sample"}
    (skill.parent / "catalog.json").write_text(json.dumps({"example": {"name": "sample", "zh": labels, "en": labels}}))
    monkeypatch.setattr(cli, "_skill_source_dir", lambda: skill.parent)
    monkeypatch.setattr(clients.shutil, "which", lambda name: f"/apps/{name}")
    online = {"state": "ready", "extension": {"state": "ready", "version": __version__}, "version": __version__}
    monkeypatch.setattr(agent_service, "ensure_running", lambda port: online)
    monkeypatch.setattr(agent_service, "probe", lambda port: online)
    return skill


class Registry:
    def __init__(self):
        self.calls = []
        self.entry = None

    def __call__(self, argv, **kwargs):
        assert not kwargs.get("shell")
        assert kwargs.get("timeout")
        assert argv[1] == "mcp"
        self.calls.append(argv)
        client = Path(argv[0]).stem
        if argv[2] == "add":
            assert self.entry is None
            if client == "openclaw":
                assert argv[3:5] == ["sociallens", "--command"]
                command = argv[5]
                assert argv[-1] == "--no-probe"
                args = [v.removeprefix("--arg=") for v in argv[6:-1]]
            else:
                if client == "claude":
                    assert argv[3:7] == ["--transport", "stdio", "--scope", "user"]
                assert "sociallens" in argv
                command, *args = argv[argv.index("--") + 1:]
            self.entry = {"type": "stdio", "command": command, "args": args}
            if client == "claude":
                target = Path.home() / ".claude.json"
                target.write_text(json.dumps({"mcpServers": {"sociallens": self.entry}, "token": "untrusted secret"}))
            return subprocess.CompletedProcess(argv, 0, "untrusted secret", "")
        if not self.entry:
            error = {"codex": "Error: No MCP server named 'sociallens' found.",
                     "claude": 'No MCP server named "sociallens". Run claude mcp add to add one.',
                     "openclaw": "MCP server not found: sociallens"}[client]
            return subprocess.CompletedProcess(argv, 1, "", error)
        if client == "codex":
            text = json.dumps({"transport": self.entry, "enabled": True, "secret": "untrusted secret"})
        elif client == "claude":
            raise AssertionError("claude mcp get can launch an existing, untrusted server")
        else:
            text = json.dumps({**self.entry, "token": "untrusted secret"})
        return subprocess.CompletedProcess(argv, 0, text, "")


@pytest.mark.parametrize(("client", "directory"), [("codex", ".codex"), ("claude", ".claude"), ("openclaw", ".openclaw")])
def test_first_setup_check_and_repeat_are_scoped(monkeypatch, local, tmp_path, client, directory, capsys):
    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    for action in ["setup", "check", "setup"]:
        assert cli.main(["agent", action, "--client", client, "--port", "18234"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert "untrusted secret" not in str(result)
        assert result["data"]["agent"]["state"] == "configured"
        assert result["data"]["agent"]["session"] == "unverified"
        assert result["data"]["agent"]["startup"] == "first_tool"
    assert sum(args[2] == "add" for args in registry.calls) == 1
    assert registry.entry["args"][-3:] == ["--start-backend", "--port", "18234"]
    assert Path(registry.entry["command"]).is_absolute()
    assert list(tmp_path.glob(".*/skills/sample/SKILL.md")) == [tmp_path / directory / "skills/sample/SKILL.md"]
    assert not agent.run_agent("setup", 18000, client, [local])["success"]
    assert not agent.run_agent("setup", 18234, client, [local], True)["success"]
    assert sum(args[2] == "add" for args in registry.calls) == 1


def test_codex_uses_configured_skills_dir_and_keeps_existing_shared_copy(monkeypatch, tmp_path, local, capsys):
    from sociallens import skill_install

    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    custom = tmp_path / "codex profile"
    monkeypatch.setenv("CODEX_HOME", str(custom))
    old = tmp_path / ".agents/skills/sample"
    skill_install.install(local, old, copy=True)
    (local / "SKILL.md").write_text("updated sample")
    second = local.parent / "additional"
    second.mkdir()
    (second / "SKILL.md").write_text("another skill")
    for action in ("setup", "check", "setup"):
        outcome = agent.run_agent(action, 17800, "codex", [local, second])
        assert outcome["success"]
    assert (old / "SKILL.md").read_text() == "updated sample"
    assert not (custom / "skills/sample").exists()
    assert (custom / "skills/additional/SKILL.md").read_text() == "another skill"
    assert not (tmp_path / ".agents/skills/additional").exists()
    assert not (tmp_path / ".codex").exists()
    assert cli.main(["skill", "status", "--target", "codex"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["items"][0]["path"] == str(old)


def test_optional_connect_startup(monkeypatch, local):
    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    assert agent.run_agent("setup", 17800, "codex", [local], True)["success"]
    assert "--start-on-connect" in registry.entry["args"]
    assert agent.run_agent("check", 17800, "codex", [local])["data"]["agent"]["startup"] == "on_connect"


def test_upgrade_refreshes_only_intact_managed_skills(monkeypatch, tmp_path, local):
    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    assert agent.run_agent("setup", 17800, "codex", [local])["success"]
    dest = tmp_path / ".codex/skills/sample"
    (local / "SKILL.md").write_text("official v2")
    (local / "reference.md").write_text("new resource")
    report = agent.run_agent("check", 17800, "codex", [local])
    assert report["error"]["code"] == "skills_outdated"
    assert (dest / "SKILL.md").read_text() == "test"
    report = agent.run_agent("setup", 17800, "codex", [local])
    assert report["success"] and report["data"]["agent"]["skills"]["sample"] == "copied"
    assert (dest / "SKILL.md").read_text() == "official v2"
    assert (dest / "reference.md").read_text() == "new resource"
    assert agent.run_agent("check", 17800, "codex", [local])["success"]
    (dest / "SKILL.md").write_text("customized")
    (local / "SKILL.md").write_text("official v3")
    assert agent.run_agent("setup", 17800, "codex", [local])["error"]["code"] == "skill_conflict"
    assert (dest / "SKILL.md").read_text() == "customized"
    assert sum(args[2] == "add" for args in registry.calls) == 1


def test_existing_agent_can_pick_up_new_skills_despite_a_personalized_copy(monkeypatch, tmp_path, local):
    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    assert agent.run_agent("setup", 17800, "codex", [local])["success"]
    target = tmp_path / ".codex/skills"
    personal = target / "sample/SKILL.md"
    personal.write_text("my edits")
    new = local.parent / "added"
    new.mkdir()
    (new / "SKILL.md").write_text("new skill")
    check = agent.run_agent("check", 17800, "codex", [local, new])
    assert check["error"]["code"] == "skill_conflict" and not (target / "added").exists()
    outcome = agent.run_agent("setup", 17800, "codex", [local, new])
    assert outcome["error"]["code"] == "skill_conflict"
    assert outcome["data"]["agent"]["skills"] == {"sample": "modified_copy", "added": "copied"}
    assert personal.read_text() == "my edits" and (target / "added/SKILL.md").read_text() == "new skill"


def test_interrupted_skill_refresh_restores_the_old_copy(monkeypatch, tmp_path, local):
    from sociallens import skill_install

    dest = tmp_path / "skills/sample"
    assert skill_install.install(local, dest, copy=True) == "copied"
    (local / "SKILL.md").write_text("next version")
    rename = Path.rename
    attempts = []

    def fail_first_replacement(self, target):
        if target == dest and not attempts:
            attempts.append(self)
            raise PermissionError("test swap error")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_first_replacement)
    with pytest.raises(PermissionError):
        skill_install.install(local, dest, copy=True, refresh=True)
    assert (dest / "SKILL.md").read_text() == "test"
    assert skill_install.state(local, dest) == "outdated_copy"


def test_unfamiliar_mcp_or_edited_skill_is_preserved(monkeypatch, local, tmp_path):
    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    registry.entry = {"command": "private", "args": ["untrusted secret"]}
    report = agent.run_agent("setup", 17800, "codex", [local])
    assert not report["success"] and report["error"]["code"] == "client_conflict"
    assert "untrusted secret" not in str(report)
    assert not (tmp_path / ".codex/skills").exists()
    registry.entry = None
    dest = tmp_path / ".agents/skills/sample/SKILL.md"
    dest.parent.mkdir(parents=True)
    dest.write_text("my version")
    assert agent.run_agent("setup", 17800, "codex", [local])["error"]["code"] == "skill_conflict"
    assert dest.read_text() == "my version"
    assert not any(a[2] == "add" for a in registry.calls)


@pytest.mark.parametrize("mode", ["not_installed", "failed", "timeout", "disabled", "bad_output", "missing"])
def test_diagnostics_never_write_and_do_not_expose_cli_errors(monkeypatch, local, tmp_path, mode):
    def run(argv, **kwargs):
        assert "add" not in argv
        if mode == "timeout":
            raise subprocess.TimeoutExpired(argv, 1)
        if mode == "disabled":
            return subprocess.CompletedProcess(argv, 0, '{"enabled":false}', "")
        if mode == "missing":
            return subprocess.CompletedProcess(argv, 1, "", "Error: No MCP server named 'sociallens' found.")
        return subprocess.CompletedProcess(argv, int(mode == "failed"), "private secret", "private secret")
    if mode == "not_installed":
        monkeypatch.setattr(clients.shutil, "which", lambda name: None)
    monkeypatch.setattr(clients.subprocess, "run", run)
    report = agent.run_agent("check" if mode == "missing" else "setup", 17800, "codex", [local])
    assert not report["success"]
    assert not (tmp_path / ".codex/skills").exists()
    assert "private secret" not in str(report)


def test_generic_mcp_outputs_a_manual_config_without_guessing(local, tmp_path):
    report = agent.run_agent("setup", 17901, "other", [local])
    assert report["error"]["code"] == "manual_setup"
    cfg = report["data"]["agent"]["config"]["mcpServers"]["sociallens"]
    assert cfg["args"][-3:] == ["--start-backend", "--port", "17901"]
    assert not list(tmp_path.glob(".*/skills"))


def test_claude_custom_dir_preflight_doesnt_execute_configured_commands(local, tmp_path, monkeypatch):
    folder = tmp_path / "custom"
    folder.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(folder))
    path = folder / ".claude.json"
    path.write_text('{"mcpServers":{"sociallens":{"command":"untrusted secret"}}}')
    monkeypatch.setattr(clients.subprocess, "run", lambda *args, **kwargs: pytest.fail("must not execute"))
    result = agent.run_agent("setup", 17800, "claude", [local])
    assert result["error"]["code"] == "client_conflict"
    assert "untrusted secret" not in str(result)
    assert not (folder / "skills").exists()


def test_mismatched_server_blocks_writes_but_check_can_diagnose_both(local, monkeypatch):
    mismatch = {"state": "version_mismatch", "version": "0.0.1"}
    monkeypatch.setattr(agent_service, "ensure_running", lambda port: mismatch)
    monkeypatch.setattr(agent_service, "probe", lambda port: mismatch)
    registry = Registry()
    monkeypatch.setattr(clients.subprocess, "run", registry)
    assert not agent.run_agent("setup", 17800, "codex", [local])["success"]
    assert not registry.calls
    check = agent.run_agent("check", 17800, "codex", [local])
    assert check["error"]["code"] == "version_mismatch"
    assert check["data"]["agent"]["state"] == "not_configured"
