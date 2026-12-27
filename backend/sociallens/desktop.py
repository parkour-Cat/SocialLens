"""Open the local console once its backend is ready, optionally using a managed release."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx

from . import updates
from .config import Settings
from .security import LOOPBACK_HOSTS


def _running(base: str) -> bool:
    try:
        with httpx.Client(base_url=base, timeout=1.0, trust_env=False) as client:
            data = client.get("/api/v1/status").json()
            return bool(data.get("success") and data["data"].get("backend_version") and "extension" in data["data"])
    except (httpx.HTTPError, ValueError, AttributeError, KeyError, TypeError):
        return False


def _start(settings: Settings, base: str, folder: Path | None) -> int:
    def ready():
        for _ in range(80):
            if _running(base):
                webbrowser.open(base + "/ui/#/setup")
                return
            time.sleep(0.25)
        print(f"Waiting for the server. Open {base}/ui/#/setup when ready.", file=sys.stderr)

    threading.Thread(target=ready, daemon=True).start()
    if folder is None:
        import uvicorn

        uvicorn.run("sociallens.asgi:app", host=settings.host, port=settings.port, log_level=settings.log_level.lower())
        return 0
    env = {**os.environ, "SOCIALLENS_DATA_DIR": str(settings.data_dir.resolve())}
    print(f"Unpacked extension: {folder / 'extension'}")
    return subprocess.call([str(updates.interpreter(folder)), "-I", "-m", "sociallens.cli", "serve",
                            "--host", settings.host, "--port", str(settings.port)], env=env)


def launch(settings: Settings, auto_update: bool = False) -> int:
    if settings.host not in LOOPBACK_HOSTS:
        print("Desktop mode requires a loopback host.", file=sys.stderr)
        return 2
    host = "[::1]" if settings.host == "::1" else settings.host
    base = f"http://{host}:{settings.port}"
    if _running(base):
        print("Using the running server. Stop it before updating.")
        webbrowser.open(base + "/ui/#/setup")
        return 0
    home = updates.root()
    if auto_update:
        try:
            updates.check(home, apply=True)
        except updates.UpdateError as exc:
            print(f"Update skipped. {exc}", file=sys.stderr)
    return _start(settings, base, updates.selected(home))
