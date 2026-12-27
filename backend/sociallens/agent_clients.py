"""Register SocialLens in one local Agent, without replacing foreign MCP entries or skills."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import skill_install

NAME = "sociallens"
START_FLAGS = {"first_tool": "--start-backend", "on_connect": "--start-on-connect"}


def _spec(port: int, startup: str) -> dict:
    # Keep the venv interpreter path. resolve() could follow a symlink to system Python.
    return {"command": str(Path(sys.executable).absolute()),
            "args": ["-I", "-m", "sociallens.mcp", START_FLAGS[startup], "--port", str(port)]}


def _invoke(program: str, args: list[str]) -> subprocess.CompletedProcess:
    # The CLI may look for project config in its working directory. Use user scope
    # from a neutral directory. Never pass caller-supplied text, or log the output.
    argv = [program, "mcp", *args]
    if os.name == "nt" and program.lower().endswith((".cmd", ".bat")) and any(
        re.search(r'[\r\n"%!&<>|^]', arg) for arg in argv
    ):
        raise ValueError("Unsupported path for a batch launcher")
    with TemporaryDirectory(prefix="sociallens-config-") as cwd:
        return subprocess.run(argv, shell=False, cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL,
                              text=True, encoding="utf-8", errors="replace", timeout=30)


def _claude_entry() -> dict | None:
    # 'claude mcp get' may launch a pre-existing server as a health check.
    # Inspect only the user entry and leave ALL writes to Claude's CLI.
    custom = os.getenv("CLAUDE_CONFIG_DIR")
    path = (Path(custom).expanduser() if custom else Path.home()) / ".claude.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError
    return servers.get(NAME, {}) if NAME in servers else None


def _entry(client: str, program: str) -> dict | None:
    if client == "claude":
        return _claude_entry()
    proc = _invoke(program, ["get" if client == "codex" else "show", NAME, "--json"])
    if proc.returncode:
        text = (proc.stdout + "\n" + proc.stderr).replace('\\"', '"')
        if (re.search(r"""No MCP server named ['"]sociallens['"] (?:found\b|in )""", text)
                or "MCP server not found: sociallens" in text):
            return None
        raise ValueError
    data = json.loads(proc.stdout)
    if data.get("enabled") is False or data.get("disabled"):
        return {}
    if client == "codex":
        entry = data["transport"]
    else:
        entry = data.get("server", data)
    if not isinstance(entry, dict):
        raise ValueError
    return entry


def _match(entry: dict, port: int) -> str | None:
    if (not isinstance(entry, dict) or entry.get("disabled") or entry.get("enabled") is False
            or entry.get("type", "stdio") != "stdio" or entry.get("url")):
        return None
    command = entry.get("command")
    for mode in START_FLAGS:
        target = _spec(port, mode)
        if (isinstance(command, str) and os.path.normcase(command) == os.path.normcase(target["command"])
                and entry.get("args") == target["args"]):
            return mode
    return None


def _register(client: str, program: str, config: dict) -> None:
    if client == "openclaw":
        args = ["add", NAME, "--command", config["command"], *["--arg=" + s for s in config["args"]], "--no-probe"]
    else:
        scope = ["--transport", "stdio", "--scope", "user"] if client == "claude" else []
        args = ["add", *scope, NAME, "--", config["command"], *config["args"]]
    if _invoke(program, args).returncode:
        raise ValueError


def configure(client: str, port: int, skills: list[Path], *, install: bool, eager: bool) -> dict:
    startup = "on_connect" if eager else "first_tool"
    config = _spec(port, startup)
    result = {"client": client, "session": "unverified", "state": "client_error", "mcp": "unknown"}
    if client == "other":
        return {**result, "state": "manual_setup", "config": {"mcpServers": {NAME: config}},
                "skill_sources": [str(s) for s in skills]}
    program = shutil.which(client)
    if not program:
        return {**result, "state": "client_missing"}
    try:
        targets = {s.name: skill_install.destination(client, s.name) for s in skills}
        if not all(path.is_absolute() for path in targets.values()):
            raise ValueError
        states = {s.name: skill_install.state(s, targets[s.name]) for s in skills}
        result["skills"] = states
        existing = _entry(client, program)
        if existing is not None:
            mode = _match(existing, port)
            if not mode or (install and eager and mode != startup):
                return {**result, "state": "client_conflict", "mcp": "conflict"}
            startup = mode
        result["startup"] = startup
        result["mcp"] = "registered" if existing is not None else "missing"
        if not skills:
            return {**result, "state": "skills_missing"}
        conflicts = set(states.values()) - {"missing", "linked", "copied", "outdated_copy"}
        # An existing, verified client can still receive new skills alongside personalized copies.
        # Never register a new client across a conflict or write beside an unrelated directory.
        if conflicts and (not install or existing is None or conflicts != {"modified_copy"}):
            return {**result, "state": "skill_conflict"}
        if not install and "outdated_copy" in states.values():
            return {**result, "state": "skills_outdated"}
        if install:
            if existing is None:
                _register(client, program, config)
                if _match(_entry(client, program) or {}, port) != startup:
                    return {**result, "mcp": "unverified"}
                result["mcp"] = "registered"
            for source in skills:
                target = targets[source.name]
                if states[source.name] in ("missing", "outdated_copy"):
                    action = skill_install.install(source, target, copy=True, refresh=True)
                    states[source.name] = skill_install.state(source, target)
                    if action.startswith("conflict_"):
                        return {**result, "state": "skill_conflict"}
        if conflicts:
            return {**result, "state": "skill_conflict"}
        ready = result["mcp"] == "registered" and all(s in ("linked", "copied") for s in states.values())
        return {**result, "state": "configured" if ready else "not_configured"}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        return result
