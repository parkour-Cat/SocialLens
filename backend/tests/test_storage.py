"""Disk usage and retention (sociallens/storage/retention.py, /api/v1/storage)."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

from sociallens.models.task import Task, TaskStatus


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="milliseconds")


def _task(db, status: TaskStatus, days_ago: float) -> str:
    t = Task(platform="bilibili", action="search_posts", status=status, result={"items": ["x" * 100]})
    t.created_at = t.updated_at = _ago(days_ago)
    db.save_task(t)
    return t.id


def _old_file(path, days_ago: float):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 10)
    ts = time.time() - days_ago * 86400
    os.utime(path, (ts, ts))


def test_usage_reports_tables_dirs_and_policy(client, app):
    db = app.state.sl.db
    _task(db, TaskStatus.DONE, 1)
    db.upsert_items("posts", "bilibili", [{"id": "BV1", "metrics": {"views": 1}}])
    body = client.get("/api/v1/storage").json()["data"]
    assert body["tables"]["tasks"]["rows"] == 1 and body["tables"]["tasks"]["bytes"] > 100
    assert body["tables"]["items"]["rows"] == 1 and body["tables"]["snapshots"]["rows"] == 1
    assert set(body["dirs"]) == {"downloads", "raw", "uploads", "traces", "logs"}
    assert body["db"]["bytes"] > 0
    assert body["policy"]["tasks"] == 30 and body["policy"]["items"] == 0
    assert body["last_prune"] is None


def test_policy_prune_keeps_user_data_and_unfinished_tasks(client, app):
    st = app.state.sl
    db = st.db
    old_done = _task(db, TaskStatus.DONE, 40)
    old_failed = _task(db, TaskStatus.FAILED, 40)
    old_running = _task(db, TaskStatus.RUNNING, 40)
    new_done = _task(db, TaskStatus.DONE, 1)
    db.upsert_items("posts", "bilibili", [{"id": "BV1"}])
    db.conn.execute("UPDATE items SET updated_at=?", (_ago(400),))
    db.save_health({"platform": "bilibili", "checked_at": _ago(40), "state": "ok"})
    db.save_health({"platform": "bilibili", "checked_at": _ago(1), "state": "ok"})
    _old_file(st.settings.raw_dir / "bilibili" / "2026-01-01" / "a.json", 40)
    _old_file(st.settings.raw_dir / "bilibili" / "today" / "b.json", 0)
    _old_file(st.settings.uploads_dir / "t1" / "000000.bin", 2)

    r = client.post("/api/v1/storage/prune", json={}).json()["data"]
    assert r["removed"]["tasks"] == 2 and r["removed"]["health"] == 1
    assert r["removed"]["raw"] == 1 and r["removed"]["uploads"] == 1
    assert "items" not in r["removed"]  # retention 0 = keep forever
    assert r["vacuumed"] is True

    assert db.get_task(old_done) is None and db.get_task(old_failed) is None
    assert db.get_task(old_running) is not None and db.get_task(new_done) is not None
    assert db.get_item("posts", "bilibili", "BV1") is not None
    assert not (st.settings.raw_dir / "bilibili" / "2026-01-01").exists()  # emptied dir removed
    assert (st.settings.raw_dir / "bilibili" / "today" / "b.json").exists()
    assert client.get("/api/v1/storage").json()["data"]["last_prune"]["removed"]["tasks"] == 2


def test_explicit_targets_override_policy(client, app):
    db = app.state.sl.db
    db.upsert_items("posts", "bilibili", [{"id": "BV1", "metrics": {"views": 1}}, {"id": "BV2"}])
    _task(db, TaskStatus.DONE, 40)
    r = client.post("/api/v1/storage/prune", json={"older_than_days": {"items": 0, "snapshots": 0}, "vacuum": False}).json()["data"]
    assert r["removed"] == {"items": 2, "snapshots": 1}
    assert r["vacuumed"] is False
    assert client.get("/api/v1/storage").json()["data"]["tables"]["tasks"]["rows"] == 1  # not in this request


def test_downloads_are_never_a_target(client, app):
    f = app.state.sl.settings.downloads_dir / "bilibili" / "u" / "BV1_0.mp4"
    _old_file(f, 400)
    r = client.post("/api/v1/storage/prune", json={"older_than_days": {"downloads": 0}})
    assert r.status_code == 400 and "downloads" in r.json()["error"]["message"]
    client.post("/api/v1/storage/prune", json={})
    assert f.exists()


def test_bad_days_rejected(client):
    r = client.post("/api/v1/storage/prune", json={"older_than_days": {"tasks": -1}})
    assert r.status_code == 400


def test_log_file_rotates(settings, tmp_path):
    import logging

    from sociallens.logging_setup import setup_logging

    logs = tmp_path / "logs"
    setup_logging("INFO", logs, max_mb=0.001, backups=2)  # ~1 KB
    lg = logging.getLogger("rot")
    for i in range(200):
        lg.info("line %d %s", i, "x" * 50)
    names = sorted(p.name for p in logs.iterdir())
    assert names == ["backend.log", "backend.log.1", "backend.log.2"]
    assert (logs / "backend.log").stat().st_size < 2048


def test_sqlite_pragmas(app):
    db = app.state.sl.db
    assert db.conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert db.conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
    assert db.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_batch_upsert_and_get_query_avoid_n_plus_1(app):
    db = app.state.sl.db
    items = [{"id": f"p{i}", "platform": "bilibili", "title": f"t{i}", "metrics": {"likes": i}} for i in range(30)]
    trace: list[str] = []
    db.conn.set_trace_callback(trace.append)
    try:
        db.upsert_items("posts", "bilibili", items)
        selects_upsert = [s for s in trace if s.lstrip().upper().startswith("SELECT")]
        assert len(selects_upsert) <= 3, selects_upsert

        qid = db.save_query("bilibili", "search_posts", {"keyword": "k"}, "posts", items)
        # Update a subset and include duplicate ID with identical metrics in the same batch.
        updated = [
            {"id": "p0", "platform": "bilibili", "title": "t0", "metrics": {"likes": 999}},
            {"id": "p0", "platform": "bilibili", "title": "t0", "metrics": {"likes": 999}},
            {"id": "p1", "platform": "bilibili", "title": "t1", "metrics": {"likes": 1}},
        ]
        db.upsert_items("posts", "bilibili", updated)
        assert [s["metrics"]["likes"] for s in db.item_history("posts", "bilibili", "p0")] == [0, 999]
        assert [s["metrics"]["likes"] for s in db.item_history("posts", "bilibili", "p1")] == [1]

        trace.clear()
        q = db.get_query(qid)
        selects_query = [s for s in trace if s.lstrip().upper().startswith("SELECT")]
        assert len(selects_query) <= 3, selects_query
        assert [it["id"] for it in q["items"]] == [f"p{i}" for i in range(30)]
        assert q["items"][0]["metrics"]["likes"] == 999
        assert q["items"][0]["metrics_then"]["likes"] == 0
        assert q["items"][5]["metrics_then"]["likes"] == 5

        # Over _IN_CHUNK (500) chunking works for both upsert_items and get_query.
        big = [{"id": f"b{i}", "platform": "bilibili", "metrics": {"views": i}} for i in range(520)]
        db.upsert_items("posts", "bilibili", big)
        big_qid = db.save_query("bilibili", "search_posts", {"keyword": "big"}, "posts", big)
        big_q = db.get_query(big_qid)
        assert len(big_q["items"]) == 520
        assert big_q["items"][519]["metrics_then"]["views"] == 519
    finally:
        db.conn.set_trace_callback(None)


def test_fts5_search_short_terms_filters_and_backfill(client, app):
    db = app.state.sl.db
    posts = [
        {
            "id": "p_camp",
            "platform": "bilibili",
            "title": "露营装备推荐指南",
            "content": "轻量化帐篷和炉头实测",
            "author": {"id": "u1", "name": "户外阿明"},
            "publish_time": "2026-11-10T08:00:00+00:00",
            "metrics": {"likes": 120},
            "tags": ["露营", "户外"],
        },
        {
            "id": "p_ai",
            "platform": "x",
            "title": "AI Agent Workflow",
            "content": "Building local tools with SQLite FTS5",
            "author": {"id": "alice_dev", "name": "Alice"},
            "publish_time": "2026-12-01T10:00:00+00:00",
            "metrics": {"likes": 500},
            "tags": ["agent", "ai"],
        },
        {
            "id": "p_old",
            "platform": "bilibili",
            "title": "咖啡手冲教程",
            "content": "水温控制技巧",
            "author": {"id": "u2", "name": "咖啡师"},
            "publish_time": "2026-01-05T12:00:00+00:00",
            "metrics": {"likes": 10},
            "tags": ["咖啡"],
        },
    ]
    db.upsert_items("posts", "bilibili", [posts[0], posts[2]])
    db.upsert_items("posts", "x", [posts[1]])
    db.upsert_items("comments", "bilibili", [{"id": "c1", "platform": "bilibili", "post_id": "p_camp", "content": "露营灯求链接", "author": {"id": "u9", "name": "读者甲"}, "likes": 8, "publish_time": "2026-11-11T09:00:00+00:00"}])

    # 3+ char trigram match (Chinese & English)
    r = client.get("/api/v1/items", params={"kind": "posts", "q": "装备推荐"}).json()["data"]
    assert [i["id"] for i in r] == ["p_camp"]
    r = client.get("/api/v1/items", params={"kind": "posts", "q": "SQLite"}).json()["data"]
    assert [i["id"] for i in r] == ["p_ai"]

    # 1-2 char short terms (Chinese & English) via LIKE on text fields
    r = client.get("/api/v1/items", params={"kind": "posts", "q": "露营"}).json()["data"]
    assert [i["id"] for i in r] == ["p_camp"]
    r = client.get("/api/v1/items", params={"kind": "posts", "q": "AI"}).json()["data"]
    assert [i["id"] for i in r] == ["p_ai"]
    # Must NOT match JSON key names like "publish_time" or "metrics"
    assert client.get("/api/v1/items", params={"kind": "posts", "q": "publish_time"}).json()["data"] == []

    # Cross-kind search
    r_all = client.get("/api/v1/items", params={"kind": "all", "q": "露营"}).json()["data"]
    assert {i["id"] for i in r_all} == {"p_camp", "c1"}

    # Filters: author, since/until (date inclusive), min_likes, order
    assert [i["id"] for i in client.get("/api/v1/items", params={"author": "alice_dev"}).json()["data"]] == ["p_ai"]
    assert [i["id"] for i in client.get("/api/v1/items", params={"author": "户外"}).json()["data"]] == ["p_camp"]
    assert [i["id"] for i in client.get("/api/v1/items", params={"since": "2026-11-10", "until": "2026-11-10"}).json()["data"]] == ["p_camp"]
    assert [i["id"] for i in client.get("/api/v1/items", params={"min_likes": 100, "order": "likes"}).json()["data"]] == ["p_ai", "p_camp"]
    assert [i["id"] for i in client.get("/api/v1/items", params={"order": "published"}).json()["data"]] == ["p_ai", "p_camp", "p_old"]

    # Backfill check (simulating existing DB upgraded to FTS5 schema)
    from sociallens.storage.db import Database

    with db.lock:
        db.conn.execute("DELETE FROM item_index")
        db.conn.execute("DELETE FROM items_fts")
        db.conn.commit()
    db2 = Database(db.path)
    try:
        assert [i["id"] for i in db2.search_items(kind="posts", q="露营")] == ["p_camp"]
    finally:
        db2.close()

    # Prune syncs index tables
    client.post("/api/v1/storage/prune", json={"older_than_days": {"items": 0}, "vacuum": False})
    assert client.get("/api/v1/items", params={"kind": "all", "q": "露营"}).json()["data"] == []
    assert db.conn.execute("SELECT COUNT(*) FROM item_index").fetchone()[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM items_fts").fetchone()[0] == 0


def test_trace_store_redacts_secrets_and_prunes(client, app):
    from sociallens.storage.traces import TraceStore, skeleton

    raw = {
        "url": "https://example.com/api/list?xsec_token=SECRET123&page=1",
        "cookie": "SESSDATA=supersecret",
        "author": {"nickname": "真实昵称", "token": "tok_abc"},
        "items": [{"id": "1", "content": "一段不能落盘的正文"}, {"id": "2", "content": "另一段"}],
    }
    sk = skeleton(raw)
    dumped = str(sk)
    for secret in ("SECRET123", "supersecret", "真实昵称", "tok_abc", "一段不能落盘的正文"):
        assert secret not in dumped
    assert sk["cookie"] == "<redacted>" and sk["author"]["token"] == "<redacted>"
    assert "url(https://example.com/api/list," in sk["url"]

    store = TraceStore(app.state.sl.settings.traces_dir)
    p = store.save("xiaohongshu", "search_posts", "parse_error", task_id="t9", error_code="parse_error", error_message="boom", raw=raw)
    assert p.exists()
    content = p.read_text(encoding="utf-8")
    assert "SECRET123" not in content and "真实昵称" not in content
    assert store.list_recent("xiaohongshu")[0]["task_id"] == "t9"

    _old_file(p, 20)
    res = client.post("/api/v1/storage/prune", json={}).json()["data"]
    assert res["removed"]["traces"] == 1 and not p.exists()
