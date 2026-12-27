"""Opt-in checks run through platform queues and remember only observed changes."""

import asyncio
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from sociallens.main import create_app
from sociallens.models.errors import ErrorCode, SocialLensError
from test_extension_link import _auth, _open

BASE = "/api/v1/tracking"


def page(*posts):
    return SimpleNamespace(id="sample", result={"items": list(posts), "cursor": "next-page"})


def post(key, likes, views=None):
    return {"id": key, "title": f"作品 {key}", "metrics": {"likes": likes, "views": views},
            "url": "https://example.org/post?xsec_token=private", "raw": {"private": True}}


def test_first_page_is_a_baseline_and_changes_survive_restart(settings, monkeypatch):
    app = create_app(settings)
    with TestClient(app) as client:
        added = client.post(BASE, json={"url": "https://space.bilibili.com/123", "label": "example"}).json()["data"]
        assert added["interval_hours"] == 0 and added["next_check"] is None
        url = BASE + "/" + str(added["id"])
        other = client.post(BASE, json={"platform": "bilibili", "user_id": "123", "interval_hours": 6}).json()["data"]
        assert not other["created"] and other["interval_hours"] == 0 and other["id"] == added["id"]
        run = AsyncMock(return_value=page(post("a", 9), post("b", 0, 45), post("a", 9)))
        monkeypatch.setattr(app.state.sl.tasks, "run", run)
        first = client.post(url + "/check").json()["data"]
        assert first["baseline"] and first["count"] == 2 and first["new"] == 0 and first["changed"] == 0
        assert run.await_count == 1 and run.await_args.args[:2] == ("bilibili", "get_user_posts")
        assert "private" not in str(first)
    app = create_app(settings)
    with TestClient(app) as client:
        run = AsyncMock(side_effect=[page(post("c", 25), post("a", 8, 20)), page(post("b", 0, 65))])
        monkeypatch.setattr(app.state.sl.tasks, "run", run)
        second = client.post(url + "/check").json()["data"]
        assert not second["baseline"] and second["changed"] == second["new"] == 1
        assert second["items"][0]["state"] == "new"
        assert second["items"][1]["delta"] == {"likes": -1}
        third = client.post(url + "/check").json()["data"]
        assert third["new"] == 0 and third["items"][0]["delta"] == {"views": 20}
        detail = client.get(url).json()["data"]
        assert [r["count"] for r in detail["runs"]] == [1, 2, 2]
        assert client.get(BASE).json()["data"][0]["last_success"] == third["checked_at"]
        assert client.get("/api/v1/items/posts/bilibili/b").json()["data"]["metrics"]["views"] == 65
        assert client.delete(url).status_code == 200
        assert client.get(url).status_code == 404
        assert client.get(BASE).json()["data"] == []


def test_schedule_needs_opt_in_online_and_no_paused_queue(client, app, monkeypatch):
    clock = datetime(2026, 12, 3, tzinfo=UTC)
    monkeypatch.setattr("sociallens.research.tracking.now_utc", lambda: clock)
    first = client.post(BASE, json={"platform": "bilibili", "user_id": "1", "interval_hours": 6}).json()["data"]
    client.post(BASE, json={"platform": "bilibili", "user_id": "2"})
    url = BASE + "/" + str(first["id"])
    tasks = app.state.sl.tasks
    run = AsyncMock(side_effect=[page(post("a", 0)), SocialLensError(ErrorCode.CAPTCHA_REQUIRED, "private token")])
    monkeypatch.setattr(tasks, "run", run)

    def tick():
        client.portal.call(app.state.sl.tracker.check_due)

    clock += timedelta(hours=7)
    tick()
    assert run.await_count == 0
    with _open(client) as ws:
        _auth(ws, actions={"bilibili": ["get_user_posts"]})
        with monkeypatch.context() as m:
            m.setattr(tasks, "status", lambda: {"bilibili": {"paused_for_s": 60}})
            tick()
            assert run.await_count == 0
        tick()
        tick()
        assert run.await_count == 1
        assert run.await_args.args[2]["id"] == "1"
        clock += timedelta(hours=7)
        tick()
        clock += timedelta(days=1)
        tick()
        assert run.await_count == 2
        record = client.get(url).json()["data"]
        assert record["last_error"] == "captcha_required" and record["next_check"] is None
        assert record["last_success"] and "private token" not in str(record)
        assert len(record["runs"]) == 2 and record["runs"][0]["error"] == "captcha_required"
        assert client.patch(url, json={"interval_hours": 0}).json()["data"]["next_check"] is None


def test_tracking_rejects_non_users_and_does_not_expose_navigation_tokens(client, app, monkeypatch):
    assert client.post(BASE, json={"url": "https://www.bilibili.com/video/BV1demo"}).status_code == 400
    assert client.post(BASE, json={"platform": "weixin_channels", "user_id": "missing"}).status_code == 404
    assert client.post(BASE, json={"platform": "x", "user_id": "d", "interval_hours": -1}).status_code == 422
    saved = client.post(BASE, json={"url": "https://www.xiaohongshu.com/user/profile/123456789012345678901234?xsec_token=private"})
    assert saved.status_code == 200 and "private" not in saved.text
    run = AsyncMock(return_value=page())
    monkeypatch.setattr(app.state.sl.tasks, "run", run)
    checked = client.post(f"{BASE}/{saved.json()['data']['id']}/check")
    assert checked.status_code == 200 and checked.json()["data"]["count"] == 0
    assert run.await_args.args[2]["xsec_token"] == "private"
    assert "private" not in client.get(BASE).text


def test_same_account_cannot_run_or_be_removed_twice_during_a_check(client, app, monkeypatch):
    item = client.post(BASE, json={"platform": "bilibili", "user_id": "7"}).json()["data"]
    route = f"{BASE}/{item['id']}"
    entered, release = threading.Event(), asyncio.Event()

    async def blocked(*_):
        entered.set()
        await asyncio.wait_for(release.wait(), 10)
        return page(post("p", 1))

    monkeypatch.setattr(app.state.sl.tasks, "run", blocked)
    pending = client.portal.start_task_soon(app.state.sl.tracker.check, item["id"])
    try:
        assert entered.wait(5)
        assert client.get(route).json()["data"]["running"]
        assert client.post(route + "/check").status_code == 400
        assert client.delete(route).status_code == 400
    finally:
        client.portal.call(release.set)
    assert pending.result(timeout=5)["baseline"]
    assert not client.get(route).json()["data"]["running"]
    assert len(client.get(route).json()["data"]["runs"]) == 1


def test_history_is_bounded_and_comparisons_are_per_account(client, app, monkeypatch):
    first, second = [
        client.post(BASE, json={"platform": "bilibili", "user_id": user}).json()["data"]["id"]
        for user in ("7", "8")
    ]
    tracker = app.state.sl.tracker
    clock = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr("sociallens.research.tracking.now_utc", lambda: clock)
    for i in range(32):
        clock += timedelta(hours=6)
        tracker._record(first, [post("shared", i)])
    assert tracker._record(second, [post("shared", 100)])["baseline"]
    old_seen = clock.isoformat()
    clock += timedelta(hours=6)
    tracker._record(first, [post("other", 1)])
    clock += timedelta(hours=6)
    tracker._record(first, [post("shared", 33)])
    runs = client.get(f"{BASE}/{first}").json()["data"]["runs"]
    assert len(runs) == 30 and runs[0]["changed"] == 1
    assert runs[0]["items"][0]["delta"] == {"likes": 2}
    assert runs[0]["items"][0]["previous_at"] == old_seen
    assert client.delete(f"{BASE}/{first}").status_code == 200
    assert len(client.get(f"{BASE}/{second}").json()["data"]["runs"]) == 1


def test_failure_in_one_scheduled_account_does_not_hide_another(client, app, monkeypatch):
    clock = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr("sociallens.research.tracking.now_utc", lambda: clock)
    for platform in ("bilibili", "youtube"):
        client.post(BASE, json={"platform": platform, "user_id": "7", "interval_hours": 6})
    clock += timedelta(hours=8)

    async def run(platform, *_):
        if platform == "bilibili":
            raise SocialLensError(ErrorCode.NOT_LOGGED_IN)
        return page(post("video", 0))

    monkeypatch.setattr(app.state.sl.tasks, "run", run)
    with _open(client) as ws:
        _auth(ws, actions={"bilibili": ["get_user_posts"], "youtube": ["get_user_posts"]})
        client.portal.call(app.state.sl.tracker.check_due)
    by_site = {a["platform"]: a for a in client.get(BASE).json()["data"]}
    assert by_site["bilibili"]["next_check"] is None
    assert by_site["youtube"]["last_run"]["baseline"] and by_site["youtube"]["next_check"]
