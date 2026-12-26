"""Tests for the thin CLI (`sociallens.cli`), doctor, and skill symlink management."""

from __future__ import annotations

import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from sociallens import cli
from sociallens.config import Settings
from sociallens.main import create_app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_backend(tmp_path):
    port = _free_port()
    settings = Settings(data_dir=tmp_path / "data", port=port, log_level="WARNING")
    app = create_app(settings)
    app.state.sl.db.upsert_items(
        "posts",
        "bilibili",
        [{"id": "BV1", "platform": "bilibili", "title": "CLI测试露营指南", "url": "https://www.bilibili.com/video/BV1/", "metrics": {"likes": 55}}],
    )
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield url, settings
    server.should_exit = True
    thread.join(10)


def test_no_args_delegates_to_server_run(monkeypatch):
    called = []
    monkeypatch.setattr("sociallens.main.run", lambda: called.append(True))
    assert cli.main([]) == 0
    assert called == [True]


def test_doctor_json_online_and_offline(live_backend, tmp_path, capsys):
    url, settings = live_backend
    report = cli.run_doctor(url, settings=settings, home=tmp_path / "home")
    assert report["ok"] is True and report["backend_online"] is True
    by_name = {c["name"]: c for c in report["checks"]}
    assert by_name["backend"]["status"] == "ok"
    assert by_name["sqlite"]["journal_mode"] == "wal" and by_name["sqlite"]["items"] == 1
    assert by_name["token"]["status"] == "ok"
    assert "ffmpeg" in by_name["tools"] and "yt_dlp" in by_name["tools"]

    # Offline doctor must still produce valid JSON without crashing
    assert cli.main(["--url", "http://127.0.0.1:1", "doctor", "--json"]) == 0
    offline_out = json.loads(capsys.readouterr().out)
    assert "checks" in offline_out and offline_out["backend_online"] is False


def test_cli_cache_transcript_resume_and_errors(live_backend, capsys):
    url, _ = live_backend
    rc = cli.main(["--url", url, "cache", "--q", "露营"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["success"] is True and [i["id"] for i in out["data"]] == ["BV1"]

    rc = cli.main(["--url", url, "-f", "md", "cache", "--q", "露营"])
    assert rc == 0
    md = capsys.readouterr().out
    assert "CLI测试露营指南" in md and "likes: 55" in md

    rc = cli.main(["--url", url, "resume", "bilibili"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["data"]["paused_for_s"] == 0

    # Error exit code 1 + hint in md mode
    rc = cli.main(["--url", url, "-f", "md", "search", "bilibili", "camping"])
    assert rc == 1
    err_txt = capsys.readouterr().err
    assert "extension_offline" in err_txt and "hint:" in err_txt

    # Transcript route without extension returns clean non-zero JSON error on B站
    rc = cli.main(["--url", url, "transcript", "bilibili", "BV1"])
    assert rc == 1
    err_json = json.loads(capsys.readouterr().out)
    assert err_json["success"] is False and err_json["error"]["code"] == "extension_offline" and err_json["error"]["hint"]


def test_cli_skill_link_status_unlink_safety(tmp_path, capsys):
    home = tmp_path / "home"
    # Pre-create a conflicting real dir and an unrelated symlink
    conflict = home / ".claude" / "skills" / "comment-insights"
    conflict.mkdir(parents=True)
    other = tmp_path / "other_skill"
    other.mkdir()
    unrelated = home / ".agents" / "skills" / "comment-insights"
    unrelated.parent.mkdir(parents=True)
    unrelated.symlink_to(other)

    # Link refuses to overwrite both conflict dir and unrelated symlink
    rc = cli.main(["skill", "link", "--target", "all", "--home", str(home)])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]["results"]
    assert any(r["action"] == "conflict_exists" for r in data)
    assert any(r["action"] == "conflict_symlink" for r in data)
    assert conflict.is_dir() and not conflict.is_symlink()
    assert unrelated.resolve() == other.resolve()

    # Fresh home: idempotent link -> status -> unlink
    clean_home = tmp_path / "clean"
    assert cli.main(["skill", "link", "--target", "agents", "--home", str(clean_home)]) == 0
    capsys.readouterr()
    assert cli.main(["skill", "link", "--target", "agents", "--home", str(clean_home)]) == 0
    res2 = json.loads(capsys.readouterr().out)["data"]["results"]
    assert all(r["action"] == "unchanged" for r in res2)

    assert cli.main(["skill", "status", "--target", "agents", "--home", str(clean_home)]) == 0
    st = json.loads(capsys.readouterr().out)["data"]["items"]
    assert st and all(x["state"] == "linked" for x in st)

    assert cli.main(["skill", "unlink", "--target", "agents", "--home", str(clean_home)]) == 0
    capsys.readouterr()
    assert cli.main(["skill", "status", "--target", "agents", "--home", str(clean_home)]) == 0
    st_after = json.loads(capsys.readouterr().out)["data"]["items"]
    assert all(x["state"] == "missing" for x in st_after)
