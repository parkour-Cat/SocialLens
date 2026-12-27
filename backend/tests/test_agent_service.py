"""First use must be repeatable, local only, and never act on an unrelated process."""
from __future__ import annotations

import asyncio
import json
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import uvicorn

from sociallens import __version__, agent_service as service, cli


def status(**changes):
    data = {
        "backend_version": __version__,
        "extension": {"online": True, "extension_version": __version__, "warnings": [], "pending_tasks": 0},
        "queues": {},
        "platforms": {
            "bilibili": {"logged_in": True, "tabs": [123], "name": "private"},
            "youtube": {"logged_in": False, "login_required": False},
            "x": {"logged_in": False, "login_required": True},
            "tiktok": {"logged_in": None, "login_required": None},
        },
    }
    data.update(changes)
    return {"success": True, "data": data}


def inspect(response):
    def handle(request):
        assert str(request.url) == "http://127.0.0.1:17999/api/v1/status"
        if isinstance(response, Exception):
            raise response
        return response

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        return service.probe(17999, client=client)


def test_probe_filters_sensitive_fields_and_keeps_unknown_login():
    result = inspect(httpx.Response(200, json=status()))
    assert result["state"] == "ready"
    assert result["extension"] == {"state": "ready", "version": __version__}
    assert result["platforms"] == {"signed_in": ["bilibili"], "public": ["youtube"], "sign_in_needed": ["x"], "unknown": ["tiktok"]}
    assert "private" not in str(result) and "123" not in str(result)
    waiting = inspect(httpx.Response(200, json=status(extension={"online": False})))
    assert waiting["extension"]["state"] == "offline"
    assert not waiting["platforms"]["signed_in"]


@pytest.mark.parametrize("response,expected", [
    (httpx.Response(200, json={"data": {"backend_version": "wrong"}}), "conflict"),
    (httpx.Response(200, json=status(backend_version="0.0.1")), "version_mismatch"),
    (httpx.Response(200, json=status(backend_version="redirect to private URL")), "conflict"),
    (httpx.Response(401), "denied"),
    (httpx.Response(302, headers={"location": "https://example.org"}), "conflict"),
    (httpx.Response(500), "conflict"),
    (httpx.Response(200, text="wrong app"), "conflict"),
    (httpx.ReadError("reset"), "conflict"),
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.ConnectError("stopped"), "offline"),
])
def test_unexpected_responses_never_count_as_an_installation(response, expected):
    result = inspect(response)
    assert result["state"] == expected
    assert "private" not in str(result)


@pytest.mark.parametrize("extension,expected", [
    ({"online": True, "extension_version": "0.0.1"}, "version_mismatch"),
    ({"online": True, "extension_version": __version__, "warnings": [{"code": "missing_actions"}]}, "missing_actions"),
    ({"online": True, "extension_version": __version__, "warnings": [{"code": "version_mismatch"}]}, "version_mismatch"),
])
def test_multiple_connections_or_missing_features_are_reported(extension, expected):
    report = inspect(httpx.Response(200, json=status(extension=extension)))
    assert report["extension"]["state"] == expected


@pytest.mark.parametrize("state", ["ready", "denied", "conflict", "timeout", "version_mismatch"])
def test_reuse_and_conflict_are_read_only(monkeypatch, state, tmp_path):
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(service, "probe", lambda port: {"state": state, "port": port})
    spawn = Mock(side_effect=AssertionError("must not spawn"))
    monkeypatch.setattr(service, "_spawn", spawn)
    assert service.ensure_running(17998)["state"] == state
    assert not list(tmp_path.iterdir())


def test_cli_rejects_remote_target_and_bad_ports(monkeypatch):
    monkeypatch.setattr(service, "ensure_running", Mock(side_effect=AssertionError("must not launch")))
    for args in [["--url", "https://example.org", "agent", "start"], ["agent", "start", "--port", "0"],
                 ["agent", "check", "--port", "65536"], ["agent", "setup", "--client", "all"]]:
        with pytest.raises(SystemExit) as err:
            cli.main(args)
        assert err.value.code == 2


def test_version_does_not_start_or_configure_anything(capsys):
    with pytest.raises(SystemExit) as result:
        cli.main(["--version"])
    assert result.value.code == 0
    assert capsys.readouterr().out.strip() == "sociallens " + __version__


def test_background_interpreter_can_print_unicode_data_path(monkeypatch, tmp_path):
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path / "隔离 data"))
    with monkeypatch.context() as m:
        launch = Mock()
        m.setattr(subprocess, "Popen", launch)
        service._spawn(17998)
    command = launch.call_args.args[0]
    # Exercise the real flags, environment and redirected output without binding
    # a socket. -I ignores PYTHONUTF8, even if CI sets it for the parent.
    banner = "import os, sys; assert sys.flags.utf8_mode; print(os.environ['SOCIALLENS_DATA_DIR'])"
    subprocess.run([*command[:command.index("-m")], "-c", banner],
                   **launch.call_args.kwargs, check=True, timeout=10)


@pytest.mark.parametrize("code,expected,started", [
    (None, "ready", True),
    (2, "ready", False),  # The competing launcher won the socket.
    (3, "start_failed", False),
])
def test_reset_during_startup_rechecks_the_child(monkeypatch, code, expected, started):
    child = Mock()
    child.poll.return_value = code
    monkeypatch.setattr(service, "_spawn", Mock(return_value=child))
    responses = Mock(side_effect=[httpx.ConnectError("offline"), httpx.ReadError("reset"),
                                  httpx.Response(200, json=status())])
    monkeypatch.setattr(httpx.Client, "get", responses)
    result = service.ensure_running(17998)
    assert result["state"] == expected
    assert result.get("started", False) is started
    assert responses.call_count == (2 if code == 3 else 3)


def test_real_concurrent_launch_reuse_and_local_stop(monkeypatch, tmp_path, capsys):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path / "隔离 data"))
    monkeypatch.setenv("SOCIALLENS_HEALTH_INTERVAL_MIN", "0")
    monkeypatch.setenv("SOCIALLENS_HOST", "0.0.0.0")
    monkeypatch.setenv("SOCIALLENS_URL", "http://example.invalid")
    args = ["--port", str(port)]
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            reports = list(pool.map(service.ensure_running, [port, port]))
        assert [r["state"] for r in reports] == ["ready", "ready"]
        assert sum(bool(r.get("started")) for r in reports) == 1
        assert cli.main(["agent", "start", *args]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["data"]["server"]["started"] is False
        assert data["data"]["server"]["extension"]["state"] == "offline"
        assert "token" not in str(data).lower()
        assert cli.main(["agent", "check", *args]) == 1
        checked = json.loads(capsys.readouterr().out)
        assert checked["error"]["code"] == "extension_offline"
        assert cli.main(["agent", "stop", *args]) == 0
        assert json.loads(capsys.readouterr().out)["data"]["server"]["state"] == "offline"
    finally:
        service.stop(port)
    assert service.probe(port)["state"] == "offline"


def test_never_stop_an_unmanaged_service(tmp_path, monkeypatch):
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(service, "probe", lambda port: {"state": "ready", "port": port})
    assert service.stop(17800)["state"] == "unmanaged"
    assert not list(tmp_path.iterdir())


async def test_reset_browser_connection_cannot_prevent_shutdown(tmp_path, monkeypatch):
    # After an abrupt Chrome exit Windows can leave a dead connection registered
    # in uvicorn. Exercise its real shutdown path and require lifetime cleanup.
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("sociallens.main.create_app", lambda settings: Mock())
    stale = Mock()
    lifetime = AsyncMock()

    async def shutdown_only(server, sockets):
        server.servers = []
        server.lifespan = lifetime
        server.server_state.connections.add(stale)
        await asyncio.wait_for(server.shutdown(sockets=sockets), timeout=7)

    monkeypatch.setattr(uvicorn.Server, "serve", shutdown_only)
    with socket.socket() as sock:
        await service._serve(sock, 18117)
    stale.shutdown.assert_called_once()
    lifetime.shutdown.assert_awaited_once()
    assert not list(tmp_path.iterdir())
