"""Tests for the thin CLI (`sociallens.cli`), doctor, and skill symlink management."""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from sociallens import cli
from sociallens.config import Settings
from sociallens.main import create_app


def test_cli_digest_preview_hides_names(monkeypatch, capsys):
    def fetch(*args, **kwargs):
        return 0, {"success": True, "data": {"others": [{"author": "DisplayName", "text": "ok"}]}}

    monkeypatch.setattr(cli, "_api", fetch)
    assert cli.main(["digest", "BV123", "--hide-authors"]) == 0
    row = json.loads(capsys.readouterr().out)["data"]["others"][0]
    assert row == {"author": None, "text": "ok"}


def test_research_cli_requests_match_the_web_limits(monkeypatch, capsys):
    requests = []

    def capture(base_url, method, path, *, body, timeout_s):
        requests.append((method, path, body, timeout_s))
        return 0, {"success": True}

    monkeypatch.setattr(cli, "_api", capture)
    assert cli.main(["report", "BV1example01", "--limit", "35", "--focus", "字幕", "--focus", "SRT"]) == 0
    assert requests[0][:3] == ("POST", "/api/v1/research/report", {
        "url": "BV1example01", "limit": 35, "max_pages": 20, "focus": ["字幕", "SRT"],
    })
    assert cli.main(["topics", "剪辑", "--platforms", "bilibili,youtube", "--posts-per-platform", "2"]) == 0
    assert requests[1][:3] == ("POST", "/api/v1/research/topics", {
        "keyword": "剪辑", "platforms": ["bilibili", "youtube"], "posts_per_platform": 2, "limit": 40, "max_pages": 2, "focus": [],
    })
    assert requests[1][3] > requests[0][3] > cli.DIGEST_WAIT_S


def test_research_cli_with_imported_digests_and_local_saved_data(live_backend, tmp_path, capsys):
    base, _ = live_backend
    capsys.readouterr()

    def run(*args):
        assert cli.main(["--url", base, *args]) == 0
        return json.loads(capsys.readouterr().out)["data"]

    files = []
    for pid in ("bilibili", "youtube"):
        p = tmp_path / (pid + ".json")
        p.write_text(json.dumps({"platform": pid, "data": {"post": {"id": "p"}, "others": [
            {"ref": "O1", "text": "怎么导出字幕？", "author": "private"},
        ]}}), encoding="utf-8-sig")
        files.append(str(p))
    report = run("report", "--digest", files[0])
    assert report["limited"] and "private" not in str(report)
    assert run("topics", "示例", "--digests", *files)["themes"][0]["posts"] == 2
    with httpx.Client(base_url=base, trust_env=False) as client:
        saved = client.post("/api/v1/library", json={"kind": "note", "title": "计划", "content": "字幕", "tags": ["剪辑"]})
        account = client.post("/api/v1/tracking", json={"platform": "bilibili", "user_id": "001"})
    assert run("library", "--q", "字幕", "--tag", "剪辑")["total"] == 1
    assert run("library", "--id", str(saved.json()["data"]["id"]))["content"] == "字幕"
    assert run("tracking")[0]["interval_hours"] == 0
    assert run("tracking", "--id", str(account.json()["data"]["id"]))["runs"] == []
    assert cli.main(["--url", base, "report", "--digest", str(tmp_path / "missing.json")]) != 0
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "bad_request"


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


def test_checks_and_doctor_explain_missing_evidence(live_backend, tmp_path, capsys):
    url, settings = live_backend
    assert cli.main(["--url", url, "checks", "--platform", "bilibili"]) == 0
    report = json.loads(capsys.readouterr().out)["data"]
    assert list(report["platforms"]) == ["bilibili"]
    assert report["summary"]["untested"] == report["summary"]["total"] > 0
    assert cli.main(["--url", url, "checks", "--verify", "BV1234567890", "--no-next"]) == 1
    result = json.loads(capsys.readouterr().out)["data"]
    assert result["checks"][0]["code"] == "extension_offline"
    assert result["summary"]["total"] == 2
    doctor = cli.run_doctor(url, settings=settings, home=tmp_path)
    actions = next(c for c in doctor["checks"] if c["name"] == "actions")
    assert actions["summary"]["blocked"] == 1
    assert "untested=" in cli._render_doctor_human(doctor) and "#/setup" in cli._render_doctor_human(doctor)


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
    try:
        unrelated.symlink_to(other, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:
            raise
        unrelated.write_text("unrelated", encoding="utf-8")

    # Link refuses to overwrite both conflict dir and unrelated symlink
    rc = cli.main(["skill", "link", "--target", "all", "--home", str(home)])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)["data"]["results"]
    assert any(r["action"] == "conflict_exists" for r in data)
    assert conflict.is_dir() and not conflict.is_symlink()
    if unrelated.is_symlink():
        assert any(r["action"] == "conflict_symlink" for r in data)
        assert unrelated.resolve() == other.resolve()
    else:
        assert unrelated.read_text(encoding="utf-8") == "unrelated"

    # Fresh home: idempotent link -> status -> unlink
    clean_home = tmp_path / "clean"
    assert cli.main(["skill", "link", "--target", "agents", "--home", str(clean_home)]) == 0
    capsys.readouterr()
    assert cli.main(["skill", "link", "--target", "agents", "--home", str(clean_home)]) == 0
    res2 = json.loads(capsys.readouterr().out)["data"]["results"]
    assert all(r["action"] == "unchanged" for r in res2)

    assert cli.main(["skill", "status", "--target", "agents", "--home", str(clean_home)]) == 0
    st = json.loads(capsys.readouterr().out)["data"]["items"]
    assert st and all(x["state"] in {"linked", "copied"} for x in st)

    assert cli.main(["skill", "unlink", "--target", "agents", "--home", str(clean_home)]) == 0
    capsys.readouterr()
    assert cli.main(["skill", "status", "--target", "agents", "--home", str(clean_home)]) == 0
    st_after = json.loads(capsys.readouterr().out)["data"]["items"]
    assert all(x["state"] == "missing" for x in st_after)


def test_skill_fallback_without_symlink_privilege(tmp_path, monkeypatch, capsys):
    def denied(*args, **kwargs):
        raise PermissionError("no symlink privilege")

    monkeypatch.setattr(Path, "symlink_to", denied)
    args = ["--target", "agents", "--home", str(tmp_path)]
    assert cli.main(["skill", "link", *args]) == 0
    rows = json.loads(capsys.readouterr().out)["data"]["results"]
    assert {r["skill"] for r in rows} >= {"comment-insights", "platform-drafts"}
    assert all(r["action"] == "copied" for r in rows)
    path = tmp_path / ".agents/skills/comment-insights"
    assert (path / "scripts/timeline.py").is_file() and not path.is_symlink()
    assert cli.main(["skill", "link", *args]) == 0
    assert all(x["action"] == "unchanged" for x in json.loads(capsys.readouterr().out)["data"]["results"])
    (path / "SKILL.md").write_text("my edits", encoding="utf-8")
    assert cli.main(["skill", "link", *args]) == 1
    assert cli.main(["skill", "unlink", *args]) == 1
    assert (path / "SKILL.md").read_text(encoding="utf-8") == "my edits"
    assert not (path.parent / "platform-drafts").exists()


def test_skill_explicit_copy_preserves_added_files(tmp_path):
    args = ["--target", "claude", "--home", str(tmp_path)]
    assert cli.main(["skill", "link", "--copy", *args]) == 0
    path = tmp_path / ".claude/skills/platform-drafts"
    assert not path.is_symlink() and (path / "SKILL.md").is_file()
    (path / "notes.md").write_text("mine", encoding="utf-8")
    assert cli.main(["skill", "unlink", *args]) == 1
    assert (path / "notes.md").is_file()
