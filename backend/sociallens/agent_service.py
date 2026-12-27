"""Manage one loopback-only backend for Agent clients, without an OS startup item."""
from __future__ import annotations

import os
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from . import __version__
from .config import default_data_dir

HOST = "127.0.0.1"
DEFAULT_PORT = 17800
VERSION = re.compile(r"\d{1,6}\.\d{1,6}\.\d{1,6}", re.ASCII)
PLATFORM = re.compile(r"[a-z][a-z0-9_]{0,47}")
Report = dict[str, Any]


def port_number(value: str | int) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    return port


def local_url(port: int) -> str:
    return f"http://{HOST}:{port_number(port)}"


def _directory() -> Path:
    # An unrelated project's .env must not redirect a background service or its data.
    return Path(os.environ.get("SOCIALLENS_DATA_DIR") or default_data_dir()).resolve()


def _summary(data: dict) -> Report:
    version = data["backend_version"]
    ext = data["extension"]
    platforms = data["platforms"]
    if (not VERSION.fullmatch(version) or not isinstance(ext["online"], bool)
            or not isinstance(platforms, dict) or not isinstance(data["queues"], dict)):
        raise ValueError("Unrecognized service")
    peer = ext.get("extension_version")
    if not isinstance(peer, str) or not VERSION.fullmatch(peer):
        peer = None
    warnings = {w.get("code") for w in ext.get("warnings", []) if isinstance(w, dict)}
    if not ext["online"]:
        state = "offline"
    elif peer != __version__ or "version_mismatch" in warnings:
        state = "version_mismatch"
    elif "missing_actions" in warnings:
        state = "missing_actions"
    else:
        state = "ready"
    sites = {"signed_in": [], "public": [], "sign_in_needed": [], "unknown": []}
    for name, site in sorted(platforms.items()):
        if not PLATFORM.fullmatch(name) or not isinstance(site, dict):
            continue
        if not ext["online"] or not isinstance(site.get("logged_in"), bool):
            group = "unknown"
        elif site["logged_in"]:
            group = "signed_in"
        elif site.get("login_required") is False:
            group = "public"
        elif site.get("login_required") is True:
            group = "sign_in_needed"
        else:
            group = "unknown"
        sites[group].append(name)
    return {
        "state": "ready" if version == __version__ else "version_mismatch", "version": version,
        "extension": {"state": state, "version": peer}, "platforms": sites,
        "busy": bool(ext.get("pending_tasks")) or any(
            q.get("pending") or q.get("running") for q in data["queues"].values() if isinstance(q, dict)
        ),
    }


def _reserve(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
        return sock
    except OSError:
        sock.close()
        raise


def probe(port: int, *, client: httpx.Client | None = None) -> Report:
    """Read only the local status endpoint. No proxy, redirects, browser pages or secrets."""
    url = local_url(port)
    if client is None:
        with httpx.Client(trust_env=False, timeout=httpx.Timeout(2.0, connect=.4)) as session:
            return probe(port, client=session)
    report = {"port": port, "state": "conflict"}
    try:
        response = client.get(url + "/api/v1/status", follow_redirects=False)
        if response.status_code in (401, 403):
            report["state"] = "denied"
        elif response.status_code == 200:
            body = response.json()
            if isinstance(body, dict) and body.get("success") is True:
                report.update(_summary(body["data"]))
    except httpx.ConnectTimeout:
        # Windows can delay reporting ECONNREFUSED for a vacant loopback port.
        for _ in range(2):
            try:
                with _reserve(port):
                    report["state"] = "offline"
                break
            except OSError:
                time.sleep(.05)  # Another client may be checking the same port.
        else:
            report.update(state="timeout", connecting=True)
    except httpx.ConnectError:
        report["state"] = "offline"
    except httpx.TimeoutException:
        report["state"] = "timeout"
    except httpx.ReadError:
        # A reset is inconclusive while our own server is starting. An unknown
        # listener must still block a fresh launch during the initial probe.
        report["interrupted"] = True
    except (httpx.HTTPError, KeyError, TypeError, AttributeError, ValueError):
        pass
    return report


def _spawn(port: int) -> subprocess.Popen:
    env = {**os.environ, "SOCIALLENS_HOST": HOST, "SOCIALLENS_PORT": str(port),
           "SOCIALLENS_DATA_DIR": str(_directory())}
    env.setdefault("SOCIALLENS_HEALTH_INTERVAL_MIN", "0")
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
               if os.name == "nt" else {"start_new_session": True})
    # -I ignores PYTHONUTF8. Even DEVNULL encodes the startup banner, including
    # data paths that may not be representable in the Windows code page.
    return subprocess.Popen(
        [sys.executable, "-I", "-X", "utf8", "-m", "sociallens.agent_service", str(port)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True, cwd=Path(__file__).parent, env=env, **options,
    )


def ensure_running(port: int = DEFAULT_PORT) -> Report:
    initial = probe(port)
    if initial.get("connecting"):
        # A competing launch may have bound the socket before accepting requests.
        with httpx.Client(trust_env=False, timeout=httpx.Timeout(4, connect=1)) as client:
            initial = probe(port, client=client)
    if initial["state"] != "offline":
        return {**initial, "started": False}
    try:
        child = _spawn(port)
    except OSError:
        return {"state": "start_failed", "port": port}
    deadline = time.monotonic() + 15
    with httpx.Client(trust_env=False, timeout=httpx.Timeout(2.0, connect=.25)) as client:
        while time.monotonic() < deadline:
            time.sleep(.15)
            current = probe(port, client=client)
            code = child.poll()
            if current["state"] not in ("offline", "timeout") and not current.get("interrupted"):
                return {**current, "started": code is None and current["state"] == "ready"}
            if code not in (None, 2):
                return {"state": "start_failed", "port": port}
    return {"state": "start_timeout" if child.poll() is None else "conflict", "port": port}


def _lease(port: int) -> Path:
    return _directory() / f".agent-{port}.run"


def stop(port: int) -> Report:
    """Ask only our own child to exit. Never terminate a PID or stop a foreground server."""
    current = probe(port)
    if current["state"] not in ("ready", "version_mismatch"):
        return current
    if current.get("busy"):
        return {"state": "busy", "port": port}
    lease = _lease(port)
    try:
        name = lease.read_text(encoding="ascii")
        if not re.fullmatch(r"[0-9a-f]{32}", name):
            raise ValueError
    except (OSError, ValueError):
        return {"state": "unmanaged", "port": port}
    request = lease.with_suffix(f".{name}.stop")
    try:
        request.touch(exist_ok=False)
    except OSError:
        return {"state": "stop_failed", "port": port}
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if not lease.exists():
                return probe(port)
            if not request.exists():
                return {"state": "busy", "port": port}
            time.sleep(.15)
        return {"state": "stop_failed", "port": port}
    finally:
        request.unlink(missing_ok=True)


async def _serve(sock: socket.socket, port: int) -> None:
    import asyncio

    import uvicorn

    from .config import Settings
    from .main import create_app

    settings = Settings(_env_file=None, host=HOST, port=port, data_dir=_directory())
    app = create_app(settings)
    # An abruptly closed browser can leave an idle Windows transport registered.
    # Bound the drain time after the busy check so lifespan cleanup can close the DB.
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level=settings.log_level.lower(),
                                          timeout_graceful_shutdown=4))
    lease = _lease(port)
    name = secrets.token_hex(16)
    request = lease.with_suffix(f".{name}.stop")
    temp = lease.with_suffix(f".{name}.new")
    with temp.open("x", encoding="ascii") as stream:
        stream.write(name)
    temp.replace(lease)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=.4)
            if request.is_file():
                state = app.state.sl
                if (state.collects._running or state.downloads._running or state.health.running
                        or state.hub.status()["pending_tasks"]
                        or any(q["running"] or q["pending"] for q in state.tasks.status().values())):
                    request.unlink(missing_ok=True)
                else:
                    server.should_exit = True
                    break
        await task
    finally:
        if lease.exists() and lease.read_text(encoding="ascii") == name:
            lease.unlink(missing_ok=True)


if __name__ == "__main__":
    import asyncio

    port = port_number(sys.argv[1])
    # Concurrent launches compete for the socket *before* touching the database.
    try:
        reserved = _reserve(port)
    except OSError:
        sys.exit(2)
    with reserved:
        reserved.listen(128)
        asyncio.run(_serve(reserved, port))
