"""Query history, metric snapshots and the Chrome-stuck diagnosis."""

from __future__ import annotations

import datetime as dt
import sqlite3

from sociallens.known_issues import KNOWN_ISSUES
from sociallens.storage.db import Database
from sociallens.tasks.manager import diagnose


def test_query_and_metric_changes_on_one_clock_tick_survive_reopen(tmp_path, monkeypatch):
    class FrozenClock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, tzinfo=tz)

    monkeypatch.setattr(dt, "datetime", FrozenClock)
    path = tmp_path / "history.sqlite"
    first = {"id": "v1", "metrics": {"likes": 1}}
    db = Database(path)
    try:
        db.upsert_items("posts", "x", [first])
        query = db.save_query("x", "search_posts", {}, "posts", [first])
    finally:
        db.close()
    db = Database(path)
    try:
        db.upsert_items("posts", "x", [dict(first, metrics={"likes": n}) for n in (20, 20, 99)])
        item = db.get_query(query)["items"][0]
        assert item["metrics_then"] == {"likes": 1}
        assert item["metrics"] == {"likes": 99}
        history = db.item_history("posts", "x", "v1")
        assert [s["metrics"]["likes"] for s in history] == [1, 20, 99]
        assert history[0]["at"] < history[1]["at"] < history[2]["at"]
    finally:
        db.close()


def test_query_binds_metrics_per_result_even_if_a_second_writer_refreshes_it(tmp_path):
    path = tmp_path / "history.sqlite"
    first, second = Database(path), Database(path)
    try:
        page = [{"id": "a", "metrics": {"likes": 1, "shares": None}},
                {"id": "a", "metrics": {"likes": 2}}, {"id": "a"}]
        first.upsert_items("posts", "x", page)
        second.upsert_items("posts", "x", [{"id": "a", "metrics": {"likes": 99}}])
        qid = first.save_query("x", "get_feed", {}, "posts", page, source="collect")
        rows = second.get_query(qid)["items"]
        assert [row["metrics_then"] for row in rows] == [{"likes": 1}, {"likes": 2}, None]
        assert all(row["metrics"] == {"likes": 99} for row in rows)
    finally:
        first.close()
        second.close()


def test_legacy_database_preserves_history_and_marks_indistinguishable_snapshots(tmp_path):
    path = tmp_path / "legacy.sqlite"
    old = sqlite3.connect(path)
    posts = [{"id": "a", "metrics": {"likes": 1}}, {"id": "b", "metrics": {"likes": 2}}]
    try:
        old.execute("""CREATE TABLE queries (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, platform TEXT, action TEXT, key TEXT,
            kind TEXT, source TEXT, first_page INTEGER, task_id TEXT, params TEXT, item_ids TEXT)""")
        old.execute("CREATE TABLE item_snapshots (kind TEXT, platform TEXT, id TEXT, at TEXT, metrics TEXT)")
        ts = "2026-11-01T10:00:00.000000+00:00"
        old.execute(
            "INSERT INTO queries VALUES(1, ?, 'x', 'get_feed', '', 'posts', 'api', 1, NULL, '{}', ?)",
            (ts, '["a","b"]'),
        )
        old.executemany("INSERT INTO item_snapshots VALUES('posts','x',?,?,?)",
                        [("a", ts, '{"likes":1}'), ("b", ts, '{"likes":2}'), ("a", ts, '{"likes":99}')])
        old.commit()
    finally:
        old.close()
    db = Database(path)
    try:
        db.upsert_items("posts", "x", posts)
        assert [r["metrics_then"] for r in db.get_query(1)["items"]] == [None, {"likes": 2}]
        assert db.save_query("x", "get_feed", {}, "posts", posts) == 2
    finally:
        db.close()


def test_query_keeps_zero_and_unknown_comment_likes_separate(app):
    db = app.state.sl.db
    comments = [{"id": "a", "likes": 0}, {"id": "b", "likes": None}]
    db.upsert_items("comments", "x", comments)
    qid = db.save_query("x", "get_comments", {}, "comments", comments)
    db.upsert_items("comments", "x", [dict(c, likes=42) for c in comments])
    rows = db.get_query(qid)["items"]
    assert [row["metrics_then"] for row in rows] == [{"likes": 0}, None]
    assert [row["likes"] for row in rows] == [42, 42]


def test_snapshots_only_on_change(app):
    db = app.state.sl.db
    post = {"id": "BV1", "platform": "bilibili", "title": "t", "metrics": {"likes": 10, "comments": 1, "views": None}}
    db.upsert_items("posts", "bilibili", [post])
    db.upsert_items("posts", "bilibili", [post])  # same numbers: no new snapshot
    db.upsert_items("posts", "bilibili", [{**post, "metrics": {"likes": 12, "comments": 1}}])
    db.upsert_items("posts", "bilibili", [{"id": "BV2", "platform": "bilibili"}])  # no metrics: nothing
    h = db.item_history("posts", "bilibili", "BV1")
    assert [s["metrics"] for s in h] == [{"likes": 10, "comments": 1}, {"likes": 12, "comments": 1}]
    assert db.item_history("posts", "bilibili", "BV2") == []


def test_query_history_roundtrip(client, app):
    db = app.state.sl.db
    items = [{"id": "a", "platform": "x", "content": "one", "metrics": {"likes": 1}}, {"id": "b", "platform": "x", "content": "two", "metrics": {"likes": 2}}]
    db.upsert_items("posts", "x", items)
    qid = db.save_query("x", "search_posts", {"keyword": "AI agent", "cursor": None, "_instance": "ext1"}, "posts", items, task_id="t1")
    db.save_query("x", "search_posts", {"keyword": "AI agent", "cursor": "c2"}, "posts", items[:1], first_page=False)
    db.save_query("youtube", "get_comments", {"post_id": "v1"}, "comments", [{"id": "c1"}], source="collect")
    db.upsert_items("posts", "x", [{**items[0], "metrics": {"likes": 99}}])  # 'a' grew after the query

    rows = client.get("/api/v1/queries").json()["data"]
    assert [r["key"] for r in rows] == ["v1", "AI agent"] and rows[1]["count"] == 2 and rows[1]["source"] == "api" and rows[1]["params"] == {"keyword": "AI agent"}
    assert len(client.get("/api/v1/queries?all_pages=true").json()["data"]) == 3
    assert [r["platform"] for r in client.get("/api/v1/queries?platform=youtube").json()["data"]] == ["youtube"]
    assert [r["id"] for r in client.get("/api/v1/queries?q=agent").json()["data"]] == [qid]
    q = client.get(f"/api/v1/queries/{qid}").json()["data"]
    assert [i["id"] for i in q["items"]] == ["a", "b"]
    assert q["items"][0]["metrics"] == {"likes": 99} and q["items"][0]["metrics_then"] == {"likes": 1}
    assert client.get("/api/v1/queries/999").status_code == 404
    h = client.get("/api/v1/items/posts/x/a/history").json()["data"]
    assert [s["metrics"]["likes"] for s in h["snapshots"]] == [1, 99]
    assert client.get("/api/v1/items/bogus/x/a/history").status_code == 400


def test_known_issues_and_diagnosis(client):
    d = client.get("/api/v1/known-issues").json()["data"]
    assert d and all({"id", "platform", "status", "title", "title_en", "detail", "detail_en", "since"} <= set(i) for i in d)
    assert {i["status"] for i in d} <= {"open", "unverified", "limit", "by_design"}
    assert len({i["id"] for i in KNOWN_ISSUES}) == len(KNOWN_ISSUES)
    assert all(i["platform"] == "extension" for i in client.get("/api/v1/known-issues?platform=extension").json()["data"])
    hit = [{"at": "2026-09-29T10:00:00+00:00", "task_id": "t1", "platform": "douyin", "action": "search_posts"}, {"at": "2026-09-29T10:01:00+00:00", "task_id": "t2", "platform": "x", "action": "get_feed"}]
    assert diagnose(hit, online=True)["chrome_stuck"] == {"since": "2026-09-29T10:00:00+00:00", "tasks": 2, "platforms": ["douyin", "x"], "hint": diagnose(hit, True)["chrome_stuck"]["hint"], "hint_en": diagnose(hit, True)["chrome_stuck"]["hint_en"]}
    assert diagnose(hit[:1], online=True) is None  # one timeout can be the site
    assert diagnose(hit, online=False) is None  # offline extension is its own alert
    assert client.get("/api/v1/status").json()["data"]["diagnosis"] is None
