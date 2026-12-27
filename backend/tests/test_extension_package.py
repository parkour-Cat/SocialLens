"""Local and store artifacts have separate trust boundaries."""
from __future__ import annotations

import hashlib
import io
import json
import runpy
import struct
import zipfile
from pathlib import Path

import pytest

from sociallens import __version__, updates

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/package_extension.py"


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
    return stream.getvalue()


def releases(folder, extra=None, *, corrupt_example=False):
    files = {name: b"test" for name in updates.EXT_FILES}
    files["manifest.json"] = (ROOT / "extension/manifest.json").read_bytes()
    if extra:
        files.update(extra)
    ext = folder / f"sociallens-extension-v{__version__}.zip"
    ext.write_bytes(archive(files))
    wheel = folder / f"sociallens-{__version__}-py3-none-any.whl"
    skills = ROOT / "skills"
    resources = {
        "sociallens/_skills/" + file.relative_to(skills).as_posix(): file.read_bytes()
        for pattern in ("catalog.json", "*/SKILL.md", "*/agents/*.yaml", "*/examples/demo.json",
                        "*/references/*.md", "*/scripts/*.py")
        for file in skills.glob(pattern)
    }
    if corrupt_example:
        resources["sociallens/_skills/sociallens-tracking/examples/demo.json"] = b"{}"
    wheel.write_bytes(archive({"sociallens/ui/" + ext.name: ext.read_bytes(),
                               "sociallens/agent.py": b"agent", "sociallens/agent_clients.py": b"clients",
                               "sociallens/agent_service.py": b"service",
                               "sociallens/skill_catalog.py": b"catalog", **resources}))
    return wheel, ext


def test_preparation_rejects_a_modified_skill_example(tmp_path):
    package = runpy.run_path(str(SCRIPT))
    _, ext = releases(tmp_path, corrupt_example=True)
    with pytest.raises(ValueError, match="skill"):
        package["prepare"](tmp_path, ext, None)
    assert not list(tmp_path.glob("sociallens-local-*.zip"))


def test_prepare_starter_and_separate_store_draft(tmp_path):
    package = runpy.run_path(str(SCRIPT))
    wheel, ext = releases(tmp_path)
    (tmp_path / "private-token.txt").write_text("private")
    package["prepare"](tmp_path, ext, tmp_path / "store")
    sums = f"SHA256SUMS-{__version__}.txt"
    starter = tmp_path / f"sociallens-local-v{__version__}.zip"
    with zipfile.ZipFile(starter) as z:
        assert set(z.namelist()) == {wheel.name, "START-HERE.txt", sums, "INSTALL_AGENT.md"} | {
            "extension/" + filename for filename in updates.EXT_FILES
        }
        assert z.read(wheel.name) == wheel.read_bytes()
        assert z.read("extension/manifest.json") == (ROOT / "extension/manifest.json").read_bytes()
        assert z.read("INSTALL_AGENT.md") == (ROOT / "INSTALL_AGENT.md").read_bytes()
        assert hashlib.sha256(wheel.read_bytes()).hexdigest() in z.read(sums).decode()
        assert "复制安装提示词" in z.read("START-HERE.txt").decode("utf-8-sig")
    for line in (tmp_path / sums).read_text().splitlines():
        digest, name = line.split("  ")
        assert digest == hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
    with zipfile.ZipFile(next((tmp_path / "store").glob("*.zip"))) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert "key" not in manifest and "128" in manifest["icons"]
        assert set(z.namelist()) == updates.EXT_FILES | set(manifest["icons"].values())
        for key, file in manifest["icons"].items():
            png = z.read(file)
            assert png.startswith(b"\x89PNG")
            assert struct.unpack(">II", png[16:24]) == (int(key), int(key))


def test_refuses_a_changed_extension_or_unexpected_files(tmp_path):
    package = runpy.run_path(str(SCRIPT))
    wheel, ext = releases(tmp_path)
    ext.write_bytes(ext.read_bytes() + b"changed")
    with pytest.raises(updates.UpdateError):
        package["prepare"](tmp_path, ext, None)
    wheel, ext = releases(tmp_path, {"../other": b"not part of an extension"})
    with pytest.raises(updates.UpdateError):
        package["prepare"](tmp_path, ext, None)
    assert not list(tmp_path.glob("sociallens-local-*.zip"))
