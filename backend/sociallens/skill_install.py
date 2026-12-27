"""Install an agent skill without replacing existing user files."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

MARKER = ".sociallens-copy.json"


def destination(client: str, name: str, home: Path | None = None) -> Path:
    """Use the selected client's home. An explicit --home always wins over the environment."""
    base = home or Path.home()

    def configured(variable: str, fallback: Path) -> Path:
        value = os.getenv(variable) if home is None else None
        return Path(value).expanduser() if value else fallback

    shared = base / ".agents" / "skills" / name
    if client == "agents":
        return shared
    if client == "claude":
        return configured("CLAUDE_CONFIG_DIR", base / ".claude") / "skills" / name
    if client == "openclaw":
        root = configured("OPENCLAW_HOME", base)
        return configured("OPENCLAW_STATE_DIR", root / ".openclaw") / "skills" / name
    if client == "codex":
        preferred = configured("CODEX_HOME", base / ".codex") / "skills" / name
        # Older releases used the shared directory. Update each existing copy in place.
        # Preserve conflicts (including dangling links) for the normal state checks.
        if not os.path.lexists(preferred) and os.path.lexists(shared):
            return shared
        return preferred
    raise ValueError("Unknown skill client")


def _manifest(root: Path) -> dict[str, str]:
    """Include added files and empty directories. Never follow directory links."""
    files = {}
    for entry in root.rglob("*"):
        if entry.is_symlink() or entry.is_junction():
            raise ValueError("linked file in a skill copy")
        if entry == root / MARKER:
            continue
        name = entry.relative_to(root).as_posix()
        if entry.is_dir():
            files[name] = "directory"
        elif entry.is_file():
            files[name] = hashlib.sha256(entry.read_bytes()).hexdigest()
        else:
            raise ValueError("unexpected file in a skill copy")
    return files


def state(source: Path, dest: Path) -> str:
    if dest.is_symlink():
        try:
            return "linked" if dest.resolve() == source.resolve() else "other_symlink"
        except (OSError, RuntimeError):
            return "other_symlink"
    if dest.is_junction():
        return "conflict_dir"
    if not dest.exists():
        return "missing"
    marker = dest / MARKER
    if not dest.is_dir() or marker.is_symlink() or not marker.is_file():
        return "conflict_dir"
    try:
        saved = json.loads(marker.read_text(encoding="utf-8"))
        if saved.get("skill") != source.name or saved.get("files") != _manifest(dest):
            return "modified_copy"
        return "copied" if saved["files"] == _manifest(source) else "outdated_copy"
    except (AttributeError, OSError, ValueError):
        return "modified_copy"


def install(source: Path, dest: Path, *, copy: bool, refresh: bool = False) -> str:
    current = state(source, dest)
    if current in {"linked", "copied"}:
        return "unchanged"
    updating = current == "outdated_copy" and refresh
    if not updating and current != "missing":
        return {"other_symlink": "conflict_symlink", "modified_copy": "conflict_modified",
                "outdated_copy": "conflict_outdated"}.get(current, "conflict_exists")

    dest.parent.mkdir(parents=True, exist_ok=True)
    if not copy and not updating:
        try:
            dest.symlink_to(source.resolve(), target_is_directory=True)
            return "linked"
        except OSError as exc:
            if not isinstance(exc, PermissionError) and getattr(exc, "winerror", None) != 1314:
                raise

    files = _manifest(source)
    with TemporaryDirectory(dir=dest.parent) as staging:
        folder = Path(staging) / source.name
        shutil.copytree(source, folder)
        (folder / MARKER).write_text(json.dumps({"skill": source.name, "files": files}), encoding="utf-8")
        if updating:
            if state(source, folder) != "copied" or state(source, dest) != "outdated_copy":
                return "conflict_modified"
            # Keep the previous copy outside the auto-cleaned staging directory.
            # Even a failed rollback must not discard the user's original files.
            backup = dest.with_name(f".{source.name}.previous-{uuid4().hex}")
            dest.rename(backup)
            try:
                if state(source, backup) != "outdated_copy":
                    raise ValueError("Skill changed during update")
                folder.rename(dest)
            except BaseException:
                if not dest.exists() and not dest.is_symlink():
                    backup.rename(dest)
                raise
            if state(source, backup) == "outdated_copy":
                shutil.rmtree(backup)
            return "updated"
        folder.rename(dest)
    return "copied"


def uninstall(source: Path, dest: Path) -> str:
    current = state(source, dest)
    if current == "linked":
        dest.unlink()
        return "unlinked"
    if current in {"copied", "outdated_copy"}:
        # Only an intact, managed copy can be removed. Never remove foreign directories.
        shutil.rmtree(dest)
        return "unlinked"
    return {"missing": "absent", "other_symlink": "skipped_other_symlink",
            "modified_copy": "conflict_modified"}.get(current, "skipped_real_dir")
