"""The launcher only updates on request. All release examples are in memory."""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import zipfile
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from sociallens import __version__, cli, desktop, updates
from sociallens.main import create_app


def archive(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for name, data in files.items():
            out.writestr(name, data)
    return buf.getvalue()


def release(version="10.2.0", *, manifest=None, extra=False):
    files = {name: b"example" for name in updates.EXT_FILES}
    files["manifest.json"] = json.dumps({"version": manifest or version, "manifest_version": 3, "name": "SocialLens"})
    if extra:
        files["../oops"] = "bad"
    extension = archive(files)
    name = f"sociallens-extension-v{version}.zip"
    wheel = archive({"sociallens/ui/" + name: extension, "sociallens/__init__.py": b"example"})
    blobs = {f"sociallens-{version}-py3-none-any.whl": wheel, name: extension}
    data = {"tag_name": f"v{version}", "prerelease": False, "draft": False, "assets": [
        {"name": key, "state": "uploaded", "size": len(body), "digest": "sha256:" + hashlib.sha256(body).hexdigest(),
         "browser_download_url": f"{updates.REPO}/releases/download/v{version}/{key}"}
        for key, body in blobs.items()]}
    return data, wheel


def mock_github(monkeypatch, data, content, redirect=None):
    requests = []

    def answer(request):
        requests.append(str(request.url))
        if str(request.url) == updates.API:
            return httpx.Response(200, json=data)
        assert str(request.url) == data["assets"][0]["browser_download_url"]
        if redirect:
            return httpx.Response(302, headers={"location": redirect})
        return httpx.Response(200, content=content)

    monkeypatch.setattr(updates, "_client", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    return requests


def test_check_from_browser_only_reads_metadata(settings, monkeypatch):
    calls = mock_github(monkeypatch, *release())
    with TestClient(create_app(settings)) as client:
        client.get("/api/v1/status")
        assert calls == []
        out = client.post("/api/v1/updates/check").json()["data"]
        assert out["available"] and out["latest"] == "10.2.0" and out["current"] == __version__
        assert calls == [updates.API]
        assert client.post("/api/v1/updates/apply").status_code in (404, 405)
        assert client.get("/api/v1/updates/check").status_code == 405


def test_release_metadata_failure_does_not_appear_as_a_broken_extension(settings, monkeypatch):
    mock_github(monkeypatch, {"tag_name": "bad"}, b"")
    with TestClient(create_app(settings)) as client:
        res = client.post("/api/v1/updates/check")
        assert res.status_code == 503 and res.json()["error"]["code"] == "update_unavailable"
        assert client.get("/api/v1/status").json()["data"]["source_checkout"] is True


def test_installation_smoke_test_shuts_down_before_removing_its_temporary_database():
    # A source build lacks the bundled ZIP. Provide a file for the download_url probe only.
    prelude = "import sociallens.api.system as system, sys, pathlib\nsystem.EXTENSION_ZIP = pathlib.Path(sys.executable)\n"
    out = subprocess.run([sys.executable, "-c", prelude + updates._SMOKE, __version__],
                         capture_output=True, timeout=30)
    assert out.returncode == 0, out.stderr[-600:]
    assert b"fallback token" not in out.stdout


@pytest.mark.parametrize("version", ["0.0.1", __version__])
def test_same_version_or_older_never_downloads(tmp_path, monkeypatch, version):
    requests = mock_github(monkeypatch, *release(version))
    assert not updates.check(tmp_path, apply=True)["available"]
    assert requests == [updates.API]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("case", ["version", "prerelease", "path", "digest", "missing", "manifest", "traversal",
                                  "size", "redirect", "zip_digest", "unavailable"])
def test_update_fails_closed_before_install(tmp_path, monkeypatch, case):
    data, wheel = release(manifest="0.0.9" if case == "manifest" else None, extra=case == "traversal")
    if case == "version":
        data["tag_name"] = "v77/../alpha"
    if case == "prerelease":
        data["prerelease"] = True
    if case == "path":
        data["assets"][0]["browser_download_url"] = "https://example.invalid/evil.whl"
    if case == "digest":
        wheel = wheel[:-1] + b"!"
    if case == "missing":
        data["assets"][0].pop("digest")
    if case == "size":
        data["assets"][0]["size"] = 2**32
    if case == "zip_digest":
        data["assets"][1]["digest"] = "sha256:" + "0" * 64
    if case == "unavailable":
        data["assets"].pop()
    requests = mock_github(monkeypatch, data, wheel, "https://example.invalid/payload" if case == "redirect" else None)
    install = Mock()
    monkeypatch.setattr(updates, "_install", install)
    with pytest.raises(updates.UpdateError):
        updates.check(tmp_path, apply=True)
    assert not (tmp_path / "active.json").exists()
    assert not any("example.invalid" in url for url in requests)
    install.assert_not_called()


def test_verified_version_is_selected_only_after_install_and_can_roll_back(tmp_path, monkeypatch):
    def install(folder, wheel, version):
        assert not wheel.is_symlink() and wheel.read_bytes() == expected
        python = updates.interpreter(folder)
        python.parent.mkdir(parents=True)
        python.write_bytes(b"placeholder")

    monkeypatch.setattr(updates, "_install", install)
    for version in ("10.2.0", "10.3.0"):
        data, expected = release(version)
        mock_github(monkeypatch, data, expected)
        out = updates.check(tmp_path, apply=True)
        assert out["installed"] == version
        assert json.loads((updates.selected(tmp_path) / "extension/manifest.json").read_text())["version"] == version
        assert not updates.check(tmp_path, apply=True)["available"]
    before = updates.selected(tmp_path)
    existing = set(tmp_path.iterdir())
    mock_github(monkeypatch, *release("10.4.0"))
    monkeypatch.setattr(updates, "_install", Mock(side_effect=updates.UpdateError("install failed")))
    with pytest.raises(updates.UpdateError):
        updates.check(tmp_path, apply=True)
    assert updates.selected(tmp_path) == before
    assert set(tmp_path.iterdir()) == existing
    assert updates.rollback(tmp_path) == "10.2.0"
    assert updates.selected(tmp_path) != before


def test_launcher_reuses_running_backend_and_updates_only_when_requested(settings, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(updates, "root", lambda: tmp_path)
    opened = Mock()
    monkeypatch.setattr(desktop.webbrowser, "open", opened)
    monkeypatch.setattr(desktop, "_running", lambda base: True)
    check = Mock(side_effect=updates.UpdateError("offline"))
    monkeypatch.setattr(updates, "check", check)
    start = Mock(return_value=0)
    monkeypatch.setattr(desktop, "_start", start)
    assert cli.main(["desktop", "--auto-update"]) == 0
    opened.assert_called_once()
    assert opened.call_args.args[0].endswith("/ui/#/setup")
    check.assert_not_called()
    start.assert_not_called()
    monkeypatch.setattr(desktop, "_running", lambda base: False)
    assert cli.main(["desktop"]) == 0
    check.assert_not_called()
    assert cli.main(["desktop", "--auto-update"]) == 0
    check.assert_called_once_with(tmp_path, apply=True)
    assert start.call_count == 2
