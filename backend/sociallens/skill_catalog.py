"""A single, local-only catalog shared by the installer, CLI, MCP tools and popup."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

REQUIRED = ("SKILL.md", "agents/openai.yaml", "examples/demo.json")


class InvalidSkill(ValueError):
    """The requested name or language is not in the catalog."""


def source_dir() -> Path | None:
    bundled = Path(__file__).parent / "_skills"
    if bundled.is_dir():
        return bundled
    backend = Path(__file__).resolve().parents[1]
    source = backend.parent / "skills"
    return source if (backend / "pyproject.toml").is_file() and source.is_dir() else None


def catalog(root: Path) -> dict[str, dict[str, Any]]:
    entries = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Invalid skill catalog")
    names = set()
    for entry in entries.values():
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or name in names:
            raise ValueError("Invalid skill name in catalog")
        names.add(name)
        folder = root.resolve() / name
        if folder.resolve() != folder or any(
            not (folder / path).is_file() or (folder / path).resolve() != folder / path for path in REQUIRED
        ):
            raise ValueError("Missing or linked skill resource in catalog")
        for lang in ("zh", "en"):
            localized = entry.get(lang)
            if not isinstance(localized, dict) or not all(
                isinstance(localized.get(k), str) and localized[k].strip() for k in ("title", "prompt", "demo")
            ):
                raise ValueError("Missing skill translation")
    return entries


def bundle_files(root: Path) -> dict[str, Path]:
    """Allow only the reviewed kinds of resources required by each catalog entry."""
    files = {"catalog.json": root / "catalog.json"}
    for entry in catalog(root).values():
        folder = root / entry["name"]
        required = [folder / name for name in REQUIRED]
        for file in [*required, *sorted(folder.glob("references/*.md")), *sorted(folder.glob("scripts/*.py"))]:
            if not file.is_file() or not file.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f"Missing or invalid skill resource {file.name}")
            files[file.relative_to(root).as_posix()] = file
    return files


def example(skill: str | None = None, language: str = "zh") -> dict[str, Any]:
    root = source_dir()
    if root is None:
        raise ValueError("Missing skill catalog")
    if language not in ("zh", "en"):
        raise InvalidSkill("Unsupported language")
    entries = catalog(root).values()
    if skill is None:
        return {"skills": [{"name": e["name"], "title": e[language]["title"], "prompt": e[language]["prompt"]}
                           for e in entries]}
    for entry in entries:
        if skill == entry["name"]:
            path = root / entry["name"] / "examples" / "demo.json"
            return {"skill": skill, "synthetic": True, "task": entry[language]["demo"],
                    "material": json.loads(path.read_text(encoding="utf-8"))}
    raise InvalidSkill("Unknown skill")
