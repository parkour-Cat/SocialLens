"""Opt-in desktop upgrades. The web API can only read release metadata.

The CLI stages a new environment and a matching unpacked extension before
changing a small pointer. A normal source checkout / uv tool is never rewritten.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import __version__

REPO = "https://github.com/parkour-Cat/SocialLens"
API = "https://api.github.com/repos/parkour-Cat/SocialLens/releases/latest"
EXT_FILES = {"manifest.json", "background.js", "content.js", "page.js", "popup.html", "popup.css", "popup.js", "work.html"}
_CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
_LIMIT = 40 * 1024 * 1024
_VERSION = r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}"


class UpdateError(Exception):
    """Public, fixed message without paths, network credentials or response data."""


def root() -> Path:
    return Path.home() / ".sociallens" / "desktop"


def interpreter(folder: Path) -> Path:
    return folder / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _version(value: str) -> tuple[int, ...]:
    if not re.fullmatch(_VERSION, value):
        raise UpdateError("Invalid stable release version.")
    return tuple(map(int, value.split(".")))


def _pointer(base: Path) -> dict:
    try:
        record = json.loads((base / "active.json").read_text(encoding="utf-8"))
        return record if isinstance(record, dict) else {}
    except (OSError, ValueError):
        return {}


def _folder(base: Path, name: str | None) -> Path | None:
    if not isinstance(name, str) or not re.fullmatch(_VERSION + r"-[0-9a-z_]{8,32}", name):
        return None
    folder = base / name
    if folder.resolve().parent != base.resolve() or not interpreter(folder).is_file():
        return None
    if _version(name.split("-")[0]) <= _version(__version__):
        return None
    return folder


def selected(base: Path) -> Path | None:
    return _folder(base, _pointer(base).get("current"))


def _activate(base: Path, current: Path | None, previous: Path | None) -> str:
    temp = base / f".{uuid.uuid4().hex}.json"
    data = {"current": current.name if current else None, "previous": previous.name if previous else None}
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(base / "active.json")
    return current.name.split("-")[0] if current else __version__


def rollback(base: Path) -> str:
    if not (current := selected(base)):
        raise UpdateError("No managed desktop version to roll back.")
    return _activate(base, _folder(base, _pointer(base).get("previous")), current)


def _client():
    return httpx.Client(timeout=15, follow_redirects=False, headers={"User-Agent": f"SocialLens/{__version__}"})


def _download(client: httpx.Client, url: str, maximum: int) -> bytes:
    for _ in range(3):
        with client.stream("GET", url) as response:
            if response.is_redirect:
                url = response.headers.get("location", "")
                parsed = urlsplit(url)
                if parsed.scheme != "https" or parsed.netloc not in _CDN:
                    raise UpdateError("Unexpected release download host.")
                continue
            response.raise_for_status()
            data = bytearray()
            for block in response.iter_bytes(65536):
                if len(data) + len(block) > maximum:
                    raise UpdateError("Release exceeds the download limit.")
                data.extend(block)
            return bytes(data)
    raise UpdateError("Too many download redirects.")


def _asset(release: dict, version: str, name: str) -> dict:
    assets = [item for item in release.get("assets", []) if isinstance(item, dict) and item.get("name") == name]
    expected = f"{REPO}/releases/download/v{version}/{name}"
    if len(assets) != 1:
        raise UpdateError("Release is missing a matching wheel or extension.")
    asset = assets[0]
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != expected
            or not isinstance(asset.get("size"), int) or not 0 < asset["size"] <= _LIMIT
            or not re.fullmatch("sha256:[0-9a-f]{64}", str(asset.get("digest")))):
        raise UpdateError("Release file metadata or SHA-256 is missing or invalid.")
    return asset


def _verify(asset: dict, body: bytes):
    if len(body) != asset["size"] or "sha256:" + hashlib.sha256(body).hexdigest() != asset["digest"]:
        raise UpdateError("Release file did not match its GitHub SHA-256 or size.")


def _extension(body: bytes, asset: dict, version: str) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(body)) as wheel:
        info = wheel.getinfo("sociallens/ui/" + asset["name"])
        if info.file_size != asset["size"] or sum(i.file_size for i in wheel.infolist()) > 4 * _LIMIT:
            raise UpdateError("Invalid size in release archive.")
        raw = wheel.read(info)
    _verify(asset, raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as ext:
        if (set(ext.namelist()) != EXT_FILES or len(ext.namelist()) != len(EXT_FILES)
                or sum(i.file_size for i in ext.infolist()) > _LIMIT):
            raise UpdateError("Unexpected extension archive contents.")
        files = {name: ext.read(name) for name in EXT_FILES}
        manifest = json.loads(files["manifest.json"])
        if manifest.get("version") != version or manifest.get("manifest_version") != 3:
            raise UpdateError("The extension version does not match the backend.")
        return files


_SMOKE = """
import contextlib, io, logging, sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from sociallens import __version__
from sociallens.main import create_app
from sociallens.config import Settings
with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
    settings = Settings(_env_file=None, data_dir=Path(tmp), health_interval_min=0, prune_interval_h=0)
    try:
        with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
            if __version__ != sys.argv[1] or client.get('/health').json()['version'] != sys.argv[1]:
                raise RuntimeError('wrong version')
            if not client.get('/api/v1/status').json()['data']['extension']['download_url']:
                raise RuntimeError('missing extension')
    finally:
        logging.shutdown()
"""


def _install(folder: Path, wheel: Path, version: str):
    uv = shutil.which("uv")
    if not uv:
        raise UpdateError("Install uv to enable desktop updates.")
    python = interpreter(folder)
    extras = [pkg for module, pkg in [("yt_dlp", "yt-dlp"), ("curl_cffi", "curl-cffi")]
              if importlib.util.find_spec(module)]
    for command in (
        [uv, "--no-config", "venv", "--python", sys.executable, str(folder / "env")],
        [uv, "--no-config", "pip", "install", "--python", str(python), "--only-binary", ":all:", str(wheel), *extras],
        [str(python), "-I", "-c", _SMOKE, version],
    ):
        try:
            subprocess.run(command, cwd=folder, check=True, timeout=180, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            raise UpdateError("Could not install or start the new version. The previous version is unchanged.") from exc


def check(base: Path | None = None, *, apply: bool = False) -> dict:
    """No base directory for web requests. Only the desktop CLI passes apply=True."""
    active = selected(base) if base else None
    current = active.name.split("-")[0] if active else __version__
    try:
        with _client() as client:
            release = json.loads(_download(client, API, 1024 * 1024))
            if (release.get("draft") is not False or release.get("prerelease") is not False
                    or not str(release.get("tag_name")).startswith("v")):
                raise UpdateError("No stable release.")
            version = release["tag_name"][1:]
            available = _version(version) > _version(current)
            result = {"current": current, "latest": version, "available": available,
                      "url": f"{REPO}/releases/tag/v{version}"}
            if not available:
                return result
            wheel = _asset(release, version, f"sociallens-{version}-py3-none-any.whl")
            ext = _asset(release, version, f"sociallens-extension-v{version}.zip")
            if not apply:
                return result
            if base is None:
                raise UpdateError("Desktop updates require a local installation directory.")
            body = _download(client, wheel["browser_download_url"], wheel["size"])
            _verify(wheel, body)
            files = _extension(body, ext, version)
        # Environments contain absolute paths. Build in their final location, retaining
        # only a successfully activated release and never touching existing folders.
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        stage = tempfile.TemporaryDirectory(dir=base, prefix=version + "-", delete=False)
        folder = Path(stage.name)
        try:
            path = folder / wheel["name"]
            path.write_bytes(body)
            (folder / "extension").mkdir()
            for name, content in files.items():
                (folder / "extension" / name).write_bytes(content)
            _install(folder, path, version)
            if selected(base) != active:
                raise UpdateError("The active release changed. Check for updates again.")
            result.update(installed=_activate(base, folder, active), extension=str(folder / "extension"))
        except Exception:
            if folder.resolve().parent == base.resolve() and selected(base) != folder:
                stage.cleanup()
            raise
        return result
    except httpx.HTTPError as exc:
        raise UpdateError("Could not reach the GitHub release service.") from exc
    except (OSError, ValueError, TypeError, KeyError, AttributeError, zipfile.BadZipFile) as exc:
        raise UpdateError("Cannot read the release or write the desktop files.") from exc
