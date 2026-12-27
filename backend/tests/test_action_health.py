"""Action-level evidence from the same requests people use, with no live network."""

import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from sociallens import __version__
from sociallens.main import create_app
from sociallens.models.errors import ErrorCode, SocialLensError
from sociallens.models.task import Task
from test_extension_link import _auth, _open

ROOT = "/api/v1/health/actions"
NOTE = "123456789012345678901234"
PATH = f"/api/v1/xiaohongshu/posts/{NOTE}/comments"


def report(client, site="xiaohongshu"):
    r = client.get(ROOT, params={"platform": site})
    assert r.status_code == 200
    data = r.json()["data"]
    assert list(data["platforms"]) == [site]
    return {(it["action"], it["stage"]): it for it in data["platforms"][site]["checks"]}


def page(*rows, more=True):
    return {"_tab": 81, "data": {
        "comments": [{"id": key, "content": text, "note_id": NOTE, "user_info": {"user_id": "example-private"}}
                     for key, text in rows], "has_more": more,
    }}


def install(app, monkeypatch, *responses):
    adapter = app.state.sl.registry.get("xiaohongshu")
    monkeypatch.setattr(adapter, "rate_limit", replace(adapter.rate_limit, interval_s=0, jitter_s=0))
    dispatch = AsyncMock(side_effect=list(responses))
    monkeypatch.setattr(app.state.sl.hub, "dispatch", dispatch)
    return dispatch


def test_empty_models_invalid_ids_and_raw_actions_cannot_inflate_evidence(settings):
    app = create_app(settings)
    with TestClient(app) as client:
        evidence = app.state.sl.tasks.evidence
        assert not evidence.begin("_system", "echo", {}, True)
        assert not evidence.begin("bilibili", "get_post", {}, False)
        assert not evidence.begin("bilibili", "echo", {}, True)
        assert not evidence.begin("bilibili", "get_play_url", {}, True)
        assert not evidence.begin("bilibili", "other", {}, True)
        read = evidence.begin("bilibili", "get_post", {}, True)
        for invalid in [{"id": "None", "title": "empty"}, {"id": "1", "title": " ", "url": "https://example.invalid",
                        "metrics": {"likes": None, "comments": None}}]:
            assert evidence.measure(read, invalid)["code"] == "no_data"
        assert evidence.measure(read, {"id": "1", "title": "hello"})["state"] == "ok"
        first = evidence.begin("bilibili", "get_comments", {}, True)
        assert evidence.measure(first, {"items": [{}]})["code"] == "no_text"
        evidence.measure(first, {"items": [{"id": "one", "content": "ok"}], "cursor": "next"})
        next_page = evidence.begin("bilibili", "get_comments", {"cursor": "next"}, True)
        assert evidence.measure(next_page, {"items": [{"id": "None", "content": "has text"}]})["code"] == "missing_ids"
        checks = report(client, "bilibili")
        assert ("get_trending", "next") not in checks
        assert not any(key[0] in {"get_play_url", "echo"} for key in checks)


def test_manual_check_hides_inputs_in_running_task_and_skips_raw_traces(settings, monkeypatch):
    task = Task(platform="bilibili", action="get_post", params={"url": "private-value"})
    assert task.public()["params"] == task.params
    task._verification = True
    assert "private-value" not in json.dumps(task.public())
    app = create_app(settings)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        install(app, monkeypatch, {"error": "private-value"}, page(("a", "private-value"), more=False))
        data = client.post(VERIFY, json={"url": URL}).json()["data"]
        assert data["checks"][0]["code"] == "parse_error"
        assert not app.state.sl.db.list_tasks(None, None)
        assert not list(settings.traces_dir.rglob("*.json*"))
        assert "private-value" not in json.dumps(data)


def test_history_marks_checks_from_a_previous_version_and_does_not_misreport_failure(settings, monkeypatch):
    app = create_app(settings)
    with TestClient(app) as client:
        evidence = app.state.sl.tasks.evidence
        read = evidence.begin("bilibili", "get_post", {}, True)
        evidence.measure(read, {"id": "1", "title": "hello"})
        monkeypatch.setattr("sociallens.tasks.evidence.__version__", "9.0.0")
        row = report(client, "bilibili")["get_post", "single"]
        assert row["state"] == "previous_version" and row["previous_state"] == "ok"
        assert row["last_ok_version"] == __version__
        evidence.failure(read, "unknown-detail-secret")
        row = report(client, "bilibili")["get_post", "single"]
        assert row["state"] == "failed" and row["code"] == "internal" and row["last_ok_version"] == __version__
        assert "unknown-detail-secret" not in client.get(ROOT).text


def test_unavailable_login_and_duplicate_run_do_not_load_pages(settings, monkeypatch):
    app = create_app(settings)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        ws.send_json({"type": "tab.state", "platform": "xiaohongshu", "logged_in": False, "tab_ids": []})
        calls = install(app, monkeypatch)
        verifier = app.state.sl.health.verifier
        verifier.active.add("xiaohongshu")
        assert client.post(VERIFY, json={"url": URL}).status_code == 400
        verifier.active.clear()
        outcome = client.post(VERIFY, json={"url": URL}).json()["data"]
        assert outcome["checks"][0]["code"] == "not_logged_in"
        assert outcome["summary"] == {"blocked": 1, "skipped": 2, "total": 3}
        calls.assert_not_called()


def test_health_tracks_real_reads_separately_and_preserves_last_success(settings, monkeypatch):
    app = create_app(settings)
    key = "get_comments", "first"
    with TestClient(app) as client:
        assert report(client)[key]["state"] == "untested"
        assert client.get(PATH).status_code == 503
        assert report(client)[key]["state"] == "blocked"
        install(app, monkeypatch, page(("one", "只存在于原话"), ("two", "")),
                SocialLensError(ErrorCode.RATE_LIMITED, "secret-access-value"))
        with _open(client) as ws:
            _auth(ws, actions={"xiaohongshu": ["get_comments"]})
            assert client.get(PATH, params={"xsec_token": "secret-access-value"}).status_code == 200
            checks = report(client)
            success = checks[key]
            assert success["state"] == "ok" and success["items"] == 2 and success["readable"] == 1
            assert success["last_ok_at"] == success["checked_at"] and success["version"] == __version__
            assert checks["get_comments", "next"]["state"] == checks["get_post", "single"]["state"] == "untested"
            assert client.get(PATH).status_code == 429
            assert not any(x in client.get(ROOT).text for x in [NOTE, "只存在于原话", "example-private", "secret-access-value"])
    with TestClient(create_app(settings)) as client:
        latest = report(client)[key]
        assert latest["state"] == "blocked" and latest["code"] == "rate_limited"
        assert latest["last_ok_at"] == success["checked_at"]
        assert latest["last_ok_version"] == __version__
        assert client.get(ROOT, params={"platform": "badsite"}).status_code == 404


VERIFY = "/api/v1/health/verify"
URL = f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=secret-access-value"


def test_paging_requires_new_readable_ids_in_the_same_scope(settings, monkeypatch):
    app = create_app(settings)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_comments"]})
        install(app, monkeypatch, page(("one", "one")), page(("one", "updated"), ("two", " ")),
                page(("two", "now readable"), ("fresh", "two")), page(("one", "old")), page(("three", "three")), page(("four", " ")))
        cursor = client.get(PATH).json()["cursor"]
        for code, count in [("no_new_items", 0), (None, 1), ("no_new_items", 0), ("no_baseline", None)]:
            path = PATH if code != "no_baseline" else PATH.replace(NOTE, NOTE[::-1])
            assert client.get(path, params={"cursor": cursor}).status_code == 200
            check = report(client)["get_comments", "next"]
            assert (check["code"], check["new_items"]) == (code, count)
            assert check["state"] == ("ok" if code is None else "unverified")
        assert client.get(PATH).status_code == 200
        assert report(client)["get_comments", "first"]["code"] == "no_text"


def test_verify_stops_on_block_and_does_not_leak_input(settings, monkeypatch):
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.post(VERIFY, json={"url": "https://example.invalid/unknown"}).status_code == 400
        data = client.post(VERIFY, json={"url": URL}).json()["data"]
        assert [r["state"] for r in data["checks"]] == ["blocked", "skipped", "skipped"]
        calls = install(app, monkeypatch, SocialLensError(ErrorCode.CAPTCHA_REQUIRED, "secret-access-value"))
        with _open(client) as ws:
            _auth(ws, actions={"xiaohongshu": ["search_posts", "get_post", "get_comments"]})
            response = client.post(VERIFY, json={"url": URL, "keyword": "private-keyword"})
            assert response.status_code == 200
            assert not any(value in response.text for value in (NOTE, "secret-access-value", "private-keyword"))
            outcome = response.json()["data"]
            assert outcome["platform"] == "xiaohongshu"
            assert [r["code"] for r in outcome["checks"]] == ["captcha_required"] * 4
            assert outcome["summary"]["blocked"] == 1 and outcome["summary"]["skipped"] == 3
            assert calls.await_count == 1
            assert report(client)["get_comments", "next"]["code"] == "captcha_required"


def test_verify_never_counts_missing_continuation_or_empty_text_as_success(settings, monkeypatch):
    app = create_app(settings)
    detail = {"note_id": NOTE, "detail": {"note": {"noteId": NOTE, "title": "Sample"}}}
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        calls = install(app, monkeypatch, detail, page(("one", "ok"), more=False),
                        detail, page(("one", " ")), detail, page(("one", "ok")))
        for extra, codes in [({}, [None, None, "no_next_page"]), ({}, [None, "no_text", "no_text"]),
                             ({"check_next": False}, [None, None])]:
            outcome = client.post(VERIFY, json={"url": URL, **extra}).json()["data"]
            assert [r["code"] for r in outcome["checks"]] == codes
            if not extra:
                assert outcome["checks"][-1]["state"] == "skipped"
        assert calls.await_count == 6
        assert not app.state.sl.tasks.list(None, None)
        assert "secret-access-value" in str(calls.await_args_list[0])


@pytest.mark.parametrize(("platform", "url"), [
    ("xiaohongshu", URL),
    ("bilibili", "BV1234567890"),
    ("douyin", "https://www.douyin.com/video/7400100000000000001"),
    ("youtube", "https://youtu.be/example0001"),
])
def test_verify_four_platforms_through_real_parsers(platform, url, settings, monkeypatch):
    fixtures = Path(__file__).parent / "fixtures" / platform
    actions = ["search_posts", "get_post", "get_comments", "get_comments_page2"]
    payloads = [json.loads((fixtures / f"{a}.json").read_text(encoding="utf-8")) for a in actions]
    # Older captures end on page one. Only the continuation signal is synthesized.
    first = payloads[2]
    if platform == "bilibili":
        first["data"]["cursor"].update(is_end=False, pagination_reply={"next_offset": "page-two"})
    elif platform == "douyin":
        first["body"]["has_more"] = 1
    elif platform == "xiaohongshu":
        first["body"]["data"]["has_more"] = True
    app = create_app(settings)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={platform: actions[:3]})
        if platform == "youtube":
            ws.send_json({"type": "tab.state", "platform": platform, "logged_in": False,
                          "login_required": False, "tab_ids": []})
            status = client.get("/api/v1/status").json()["data"]["platforms"][platform]
            assert status["logged_in"] is False and status["login_required"] is False
        st = app.state.sl
        adapter = st.registry.get(platform)
        monkeypatch.setattr(adapter, "rate_limit", replace(adapter.rate_limit, interval_s=0, jitter_s=0))
        monkeypatch.setattr(adapter, "action_rate_limits", {})
        calls = AsyncMock(side_effect=payloads)
        monkeypatch.setattr(st.hub, "dispatch", calls)
        response = client.post(VERIFY, json={"url": url, "keyword": "sample"})
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["summary"] == {"ok": 4, "total": 4}, data["checks"]
        assert [c.args[0]["action"] for c in calls.await_args_list] == [*actions[:3], "get_comments"]
        assert not any(c.args[0]["params"].get("allow_anonymous") for c in calls.await_args_list)
        checks = report(client, platform)
        assert checks["get_comments", "first"]["readable"] > 0
        assert checks["get_comments", "next"]["new_items"] > 0
        assert checks["get_post", "single"]["items"] == 1
        assert checks["search_posts", "first"]["last_ok_at"]
        assert checks["search_posts", "next"]["state"] == "untested"
        assert not st.db.list_tasks(None, None)
        assert not st.health.verifier.active
