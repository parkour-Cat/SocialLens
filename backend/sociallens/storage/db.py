"""SQLite persistence. Stage 0 only stores tasks; data tables come with the first platform."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from ..models.task import Task

_IN_CHUNK = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_platform_status ON tasks(platform, status);
CREATE TABLE IF NOT EXISTS items (
    kind TEXT NOT NULL,          -- posts | users | comments
    platform TEXT NOT NULL,
    id TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (kind, platform, id)
);
CREATE TABLE IF NOT EXISTS health (
    platform TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    state TEXT NOT NULL,         -- ok | broken | blocked | skipped
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_health_platform ON health(platform, checked_at);
CREATE TABLE IF NOT EXISTS risk_events (
    platform TEXT NOT NULL,
    at TEXT NOT NULL,
    code TEXT NOT NULL,          -- captcha_required | rate_limited
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_platform ON risk_events(platform, at);
CREATE TABLE IF NOT EXISTS queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    platform TEXT NOT NULL,
    action TEXT NOT NULL,
    key TEXT NOT NULL,           -- keyword / post id / user id: what the query was about
    kind TEXT NOT NULL,          -- posts | users | comments
    source TEXT NOT NULL,        -- api | multi_search | collect
    first_page INTEGER NOT NULL, -- 0 for cursor continuations
    task_id TEXT,
    params TEXT NOT NULL,
    item_ids TEXT NOT NULL       -- JSON list, in result order
);
CREATE INDEX IF NOT EXISTS idx_queries_at ON queries(at);
CREATE TABLE IF NOT EXISTS item_snapshots (
    kind TEXT NOT NULL,
    platform TEXT NOT NULL,
    id TEXT NOT NULL,
    at TEXT NOT NULL,
    metrics TEXT NOT NULL        -- JSON, written only when it differs from the previous snapshot
);
CREATE INDEX IF NOT EXISTS idx_snapshots_item ON item_snapshots(kind, platform, id, at);
CREATE TABLE IF NOT EXISTS item_index (
    kind TEXT NOT NULL,
    platform TEXT NOT NULL,
    id TEXT NOT NULL,
    author_id TEXT,
    author_name TEXT,
    publish_time TEXT,
    likes INTEGER,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (kind, platform, id)
);
CREATE INDEX IF NOT EXISTS idx_item_index_filter ON item_index(kind, platform, publish_time, likes);
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    kind UNINDEXED,
    platform UNINDEXED,
    id UNINDEXED,
    title,
    content,
    author_name,
    tags,
    tokenize='trigram'
);
"""


def _extract_index_fields(kind: str, it: dict) -> tuple[str | None, str | None, str | None, int | None, str, str, str]:
    """Extract (author_id, author_name, publish_time, likes, title, content, tags) for indexing."""
    author = it.get("author") if isinstance(it.get("author"), dict) else {}
    if kind == "users":
        aid = str(it.get("id")) if it.get("id") is not None else None
        aname = str(it.get("name") or "")
        return aid, aname or None, None, None, aname, str(it.get("bio") or ""), ""
    if kind == "comments":
        aid = str(author.get("id")) if author.get("id") is not None else None
        aname = str(author.get("name") or "")
        raw_likes = it.get("likes")
        likes = raw_likes if isinstance(raw_likes, int) and not isinstance(raw_likes, bool) else None
        pub = str(it.get("publish_time")) if it.get("publish_time") else None
        return aid, aname or None, pub, likes, "", str(it.get("content") or ""), ""
    # posts (default)
    aid = str(author.get("id")) if author.get("id") is not None else None
    aname = str(author.get("name") or "")
    metrics = it.get("metrics") if isinstance(it.get("metrics"), dict) else {}
    raw_likes = metrics.get("likes")
    likes = raw_likes if isinstance(raw_likes, int) and not isinstance(raw_likes, bool) else None
    pub = str(it.get("publish_time")) if it.get("publish_time") else None
    raw_tags = it.get("tags")
    tags = " ".join(str(t) for t in raw_tags if t) if isinstance(raw_tags, list) else ""
    return aid, aname or None, pub, likes, str(it.get("title") or ""), str(it.get("content") or ""), tags


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# Heavy parts of a task result that list views leave out (see list_tasks).
TRIM_PATHS = ("$.result.items", "$.result.raw")


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.executescript(SCHEMA)
        n_items = self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        n_idx = self.conn.execute("SELECT COUNT(*) FROM item_index").fetchone()[0]
        n_fts = self.conn.execute("SELECT COUNT(*) FROM items_fts").fetchone()[0]
        if n_items != n_idx or n_items != n_fts:
            self.rebuild_search_index()

    def rebuild_search_index(self) -> int:
        with self.lock:
            rows = self.conn.execute("SELECT kind, platform, id, updated_at, body FROM items").fetchall()
            idx_rows = []
            fts_rows = []
            for r in rows:
                it = json.loads(r["body"])
                if not isinstance(it, dict):
                    continue
                aid, aname, pub, likes, title, content, tags = _extract_index_fields(r["kind"], it)
                idx_rows.append((r["kind"], r["platform"], r["id"], aid, aname, pub, likes, r["updated_at"]))
                fts_rows.append((r["kind"], r["platform"], r["id"], title, content, aname or "", tags))
            self.conn.execute("DELETE FROM item_index")
            self.conn.execute("DELETE FROM items_fts")
            if idx_rows:
                self.conn.executemany(
                    "INSERT INTO item_index(kind, platform, id, author_id, author_name, publish_time, likes, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                    idx_rows,
                )
                self.conn.executemany(
                    "INSERT INTO items_fts(kind, platform, id, title, content, author_name, tags) VALUES(?,?,?,?,?,?,?)",
                    fts_rows,
                )
            self.conn.commit()
            return len(idx_rows)

    def sync_deleted_items(self) -> None:
        """Drop orphan rows in item_index and items_fts whose items row was deleted."""
        with self.lock:
            self.conn.execute(
                "DELETE FROM item_index WHERE NOT EXISTS (SELECT 1 FROM items WHERE items.kind=item_index.kind AND items.platform=item_index.platform AND items.id=item_index.id)"
            )
            self.conn.execute(
                "DELETE FROM items_fts WHERE NOT EXISTS (SELECT 1 FROM items WHERE items.kind=items_fts.kind AND items.platform=items_fts.platform AND items.id=items_fts.id)"
            )
            self.conn.commit()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def save_task(self, task: Task) -> None:
        with self.lock:
            self.conn.execute(
                """INSERT INTO tasks(id, platform, action, status, created_at, updated_at, body)
                   VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET status=excluded.status,
                       updated_at=excluded.updated_at, body=excluded.body""",
                (
                    task.id,
                    task.platform,
                    task.action,
                    task.status.value,
                    task.created_at,
                    task.updated_at,
                    task.model_dump_json(),
                ),
            )
            self.conn.commit()

    def get_task(self, task_id: str) -> Task | None:
        with self.lock:
            row = self.conn.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
        return Task.model_validate_json(row["body"]) if row else None

    def list_tasks(self, platform: str | None = None, status: str | None = None, limit: int = 100, action: str | None = None, trim: bool = False) -> list[Task]:
        """Newest first. trim=True drops result.items and result.raw inside SQLite (they are ~90% of
        a task's size and lists only show progress) and puts their count in result.item_count."""
        if trim:
            sql = f"SELECT json_remove(body, {', '.join(repr(p) for p in TRIM_PATHS)}) AS body, json_array_length(body, '$.result.items') AS n FROM tasks"
        else:
            sql = "SELECT body, NULL AS n FROM tasks"
        clauses, args = [], []
        for col, val in (("platform", platform), ("status", status), ("action", action)):
            if val:
                clauses.append(f"{col}=?")
                args.append(val)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.conn.execute(sql, args).fetchall()
        out = []
        for r in rows:
            t = Task.model_validate_json(r["body"])
            if r["n"] is not None and isinstance(t.result, dict):
                t.result["item_count"] = r["n"]
            out.append(t)
        return out

    def count_tasks(self, platform: str, status: str) -> int:
        with self.lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS n FROM tasks WHERE platform=? AND status=?", (platform, status)
            ).fetchone()
        return int(row["n"])

    # ---- normalized items cache -------------------------------------------

    def upsert_items(self, kind: str, platform: str, items: list[dict]) -> int:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat(timespec="microseconds")  # snapshots and queries must order within a second
        rows = [(kind, platform, str(it["id"]), now, self._dumps(it)) for it in items if isinstance(it, dict) and it.get("id")]
        if not rows:
            return 0
        idx_rows = []
        fts_keys = []
        fts_rows = []
        for it in items:
            if not (isinstance(it, dict) and it.get("id")):
                continue
            iid = str(it["id"])
            aid, aname, pub, likes, title, content, tags = _extract_index_fields(kind, it)
            idx_rows.append((kind, platform, iid, aid, aname, pub, likes, now))
            fts_keys.append((kind, platform, iid))
            fts_rows.append((kind, platform, iid, title, content, aname or "", tags))
        metric_entries: list[tuple[str, dict]] = []
        for it in items:
            if not (isinstance(it, dict) and it.get("id") and isinstance(it.get("metrics"), dict)):
                continue
            metrics = {k: v for k, v in it["metrics"].items() if v is not None}
            if metrics:
                metric_entries.append((str(it["id"]), metrics))
        with self.lock:
            self.conn.executemany(
                """INSERT INTO items(kind, platform, id, updated_at, body) VALUES(?,?,?,?,?)
                   ON CONFLICT(kind, platform, id) DO UPDATE SET updated_at=excluded.updated_at, body=excluded.body""",
                rows,
            )
            self.conn.executemany(
                """INSERT INTO item_index(kind, platform, id, author_id, author_name, publish_time, likes, updated_at)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(kind, platform, id) DO UPDATE SET
                       author_id=excluded.author_id, author_name=excluded.author_name,
                       publish_time=excluded.publish_time, likes=excluded.likes,
                       updated_at=excluded.updated_at""",
                idx_rows,
            )
            self.conn.executemany("DELETE FROM items_fts WHERE kind=? AND platform=? AND id=?", fts_keys)
            self.conn.executemany(
                "INSERT INTO items_fts(kind, platform, id, title, content, author_name, tags) VALUES(?,?,?,?,?,?,?)",
                fts_rows,
            )
            # Metric history: one snapshot per change, so a post seen ten times with the same counts
            # costs one row and a growing post keeps its curve.
            snaps = []
            if metric_entries:
                unique_ids = list(dict.fromkeys(iid for iid, _ in metric_entries))
                latest: dict[str, dict] = {}
                for start in range(0, len(unique_ids), _IN_CHUNK):
                    chunk = unique_ids[start : start + _IN_CHUNK]
                    placeholders = ",".join("?" for _ in chunk)
                    snap_rows = self.conn.execute(
                        f"""SELECT id, metrics FROM (
                                SELECT id, metrics,
                                       ROW_NUMBER() OVER (PARTITION BY id ORDER BY at DESC, rowid DESC) AS rn
                                FROM item_snapshots
                                WHERE kind=? AND platform=? AND id IN ({placeholders})
                            ) WHERE rn = 1""",
                        (kind, platform, *chunk),
                    ).fetchall()
                    for sr in snap_rows:
                        latest[sr["id"]] = json.loads(sr["metrics"])
                for iid, metrics in metric_entries:
                    if latest.get(iid) != metrics:
                        snaps.append((kind, platform, iid, now, json.dumps(metrics, ensure_ascii=False)))
                        latest[iid] = metrics
            if snaps:
                self.conn.executemany("INSERT INTO item_snapshots(kind, platform, id, at, metrics) VALUES(?,?,?,?,?)", snaps)
            self.conn.commit()
        return len(rows)

    # ---- query history ------------------------------------------------------

    @staticmethod
    def query_key(params: dict) -> str:
        for k in ("keyword", "post_id", "user_id", "id", "comment_id"):
            if params.get(k):
                return str(params[k])
        return ""

    def save_query(self, platform: str, action: str, params: dict, kind: str, items: list[dict], *, source: str = "api", task_id: str | None = None, first_page: bool = True) -> int:
        from datetime import datetime, timezone

        clean = {k: v for k, v in params.items() if not str(k).startswith("_") and v is not None}
        ids = [str(it["id"]) for it in items if isinstance(it, dict) and it.get("id")]
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO queries(at, platform, action, key, kind, source, first_page, task_id, params, item_ids) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(timespec="microseconds"), platform, action, self.query_key(clean), kind, source, 1 if first_page else 0, task_id, json.dumps(clean, ensure_ascii=False), json.dumps(ids)),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    @staticmethod
    def _query_row(r) -> dict:
        ids = json.loads(r["item_ids"])
        return {"id": r["id"], "at": r["at"], "platform": r["platform"], "action": r["action"], "key": r["key"], "kind": r["kind"], "source": r["source"], "first_page": bool(r["first_page"]), "task_id": r["task_id"], "params": json.loads(r["params"]), "count": len(ids)}

    def list_queries(self, platform: str | None = None, action: str | None = None, q: str | None = None, limit: int = 100, all_pages: bool = False) -> list[dict]:
        sql, clauses, args = "SELECT * FROM queries", [], []
        if not all_pages:
            clauses.append("first_page=1")
        if platform:
            clauses.append("platform=?")
            args.append(platform)
        if action:
            clauses.append("action=?")
            args.append(action)
        if q:
            clauses.append("key LIKE ?")
            args.append(f"%{q}%")
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY at DESC, id DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.conn.execute(sql, args).fetchall()
        return [self._query_row(r) for r in rows]

    def get_query(self, query_id: int) -> dict | None:
        """The query plus its items as they are cached now, each with `metrics_then` (the newest
        snapshot at or before the query) so old results still show the numbers of that day."""
        with self.lock:
            r = self.conn.execute("SELECT * FROM queries WHERE id=?", (query_id,)).fetchone()
            if r is None:
                return None
            out = self._query_row(r)
            item_ids = json.loads(r["item_ids"])
            unique_ids = list(dict.fromkeys(item_ids))
            bodies: dict[str, dict] = {}
            snaps: dict[str, dict] = {}
            for start in range(0, len(unique_ids), _IN_CHUNK):
                chunk = unique_ids[start : start + _IN_CHUNK]
                placeholders = ",".join("?" for _ in chunk)
                for br in self.conn.execute(
                    f"SELECT id, body FROM items WHERE kind=? AND platform=? AND id IN ({placeholders})",
                    (out["kind"], out["platform"], *chunk),
                ).fetchall():
                    bodies[br["id"]] = json.loads(br["body"])
                for sr in self.conn.execute(
                    f"""SELECT id, metrics FROM (
                            SELECT id, metrics,
                                   ROW_NUMBER() OVER (PARTITION BY id ORDER BY at DESC, rowid DESC) AS rn
                            FROM item_snapshots
                            WHERE kind=? AND platform=? AND at<=? AND id IN ({placeholders})
                        ) WHERE rn = 1""",
                    (out["kind"], out["platform"], out["at"], *chunk),
                ).fetchall():
                    snaps[sr["id"]] = json.loads(sr["metrics"])
        out["items"] = [{**bodies[iid], "metrics_then": snaps.get(iid)} for iid in item_ids if iid in bodies]
        return out

    def item_history(self, kind: str, platform: str, item_id: str, limit: int = 200) -> list[dict]:
        """Oldest first."""
        with self.lock:
            rows = self.conn.execute("SELECT at, metrics FROM item_snapshots WHERE kind=? AND platform=? AND id=? ORDER BY at ASC, rowid ASC LIMIT ?", (kind, platform, item_id, limit)).fetchall()
        return [{"at": r["at"], "metrics": json.loads(r["metrics"])} for r in rows]

    def save_health(self, rec: dict) -> None:
        with self.lock:
            self.conn.execute("INSERT INTO health (platform, checked_at, state, body) VALUES (?, ?, ?, ?)", (rec["platform"], rec["checked_at"], rec["state"], json.dumps(rec, ensure_ascii=False)))
            self.conn.commit()

    def health_history(self, platform: str, limit: int = 50) -> list[dict]:
        """Newest first."""
        with self.lock:
            rows = self.conn.execute("SELECT body FROM health WHERE platform=? ORDER BY checked_at DESC, rowid DESC LIMIT ?", (platform, limit)).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def save_risk_event(self, ev: dict) -> None:
        with self.lock:
            self.conn.execute("INSERT INTO risk_events (platform, at, code, body) VALUES (?, ?, ?, ?)", (ev["platform"], ev["at"], ev["code"], json.dumps(ev, ensure_ascii=False)))
            self.conn.commit()

    def risk_events(self, platform: str | None = None, limit: int = 100) -> list[dict]:
        """Newest first."""
        sql, args = "SELECT body FROM risk_events", []
        if platform:
            sql += " WHERE platform=?"
            args.append(platform)
        sql += " ORDER BY at DESC, rowid DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.conn.execute(sql, args).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def get_item(self, kind: str, platform: str, item_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT body FROM items WHERE kind=? AND platform=? AND id=?", (kind, platform, item_id)).fetchone()
        return json.loads(row["body"]) if row else None

    def cached_item_ids(self, kind: str, platform: str, ids: list[str]) -> set[str]:
        unique = list(dict.fromkeys(str(i) for i in ids if i is not None and str(i)))
        if not unique:
            return set()
        found: set[str] = set()
        with self.lock:
            for start in range(0, len(unique), _IN_CHUNK):
                chunk = unique[start : start + _IN_CHUNK]
                placeholders = ",".join("?" for _ in chunk)
                rows = self.conn.execute(
                    f"SELECT id FROM items WHERE kind=? AND platform=? AND id IN ({placeholders})",
                    (kind, platform, *chunk),
                ).fetchall()
                found.update(r["id"] for r in rows)
        return found

    def search_items(
        self,
        kind: str | None = "posts",
        platform: str | None = None,
        q: str | None = None,
        author: str | None = None,
        since: str | None = None,
        until: str | None = None,
        min_likes: int | None = None,
        order: str = "updated",
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        terms = [t for t in (q or "").split() if t]
        fts_terms = [t for t in terms if len(t) >= 3]
        short_terms = [t for t in terms if len(t) < 3]

        sql = (
            "SELECT i.body FROM items i "
            "JOIN item_index idx ON idx.kind=i.kind AND idx.platform=i.platform AND idx.id=i.id "
        )
        if terms:
            sql += "JOIN items_fts ON items_fts.kind=i.kind AND items_fts.platform=i.platform AND items_fts.id=i.id "

        clauses: list[str] = []
        args: list = []
        if kind and kind != "all":
            clauses.append("i.kind=?")
            args.append(kind)
        if platform:
            clauses.append("i.platform=?")
            args.append(platform)
        if fts_terms:
            fts_query = " ".join('"' + t.replace('"', '""') + '"' for t in fts_terms)
            clauses.append("items_fts MATCH ?")
            args.append(fts_query)
        for st in short_terms:
            clauses.append(
                "LOWER(items_fts.title || ' ' || items_fts.content || ' ' || items_fts.author_name || ' ' || items_fts.tags) LIKE ? ESCAPE '\\'"
            )
            args.append(f"%{_escape_like(st.lower())}%")
        if author:
            clauses.append("(LOWER(COALESCE(idx.author_id, ''))=LOWER(?) OR LOWER(COALESCE(idx.author_name, '')) LIKE ? ESCAPE '\\')")
            args.extend([author, f"%{_escape_like(author.lower())}%"])
        if since:
            clauses.append("COALESCE(idx.publish_time, idx.updated_at) >= ?")
            args.append(since)
        if until:
            upper = f"{until}\uffff" if len(until) == 10 else until
            clauses.append("COALESCE(idx.publish_time, idx.updated_at) <= ?")
            args.append(upper)
        if min_likes is not None:
            clauses.append("idx.likes IS NOT NULL AND idx.likes >= ?")
            args.append(min_likes)

        if clauses:
            sql += "WHERE " + " AND ".join(clauses) + " "
        if order == "published":
            sql += "ORDER BY COALESCE(idx.publish_time, '') DESC, idx.updated_at DESC "
        elif order == "likes":
            sql += "ORDER BY COALESCE(idx.likes, -1) DESC, idx.updated_at DESC "
        else:
            sql += "ORDER BY idx.updated_at DESC "
        sql += "LIMIT ? OFFSET ?"
        args.extend([limit, offset])

        with self.lock:
            rows = self.conn.execute(sql, args).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def list_items(self, kind: str, platform: str | None = None, limit: int = 100) -> list[dict]:
        return self.search_items(kind=kind, platform=platform, limit=limit)

    @staticmethod
    def _dumps(obj) -> str:
        return json.dumps(obj, ensure_ascii=False)
