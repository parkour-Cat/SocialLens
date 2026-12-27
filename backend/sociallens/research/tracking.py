"""Opt-in first-page checks for accounts, routed through the existing platform queues."""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from ..logging_setup import get_logger
from ..models.errors import ErrorCode, SocialLensError
from ..storage.db import Database
from ..tasks.manager import TaskManager
from ..ws.hub import ExtensionHub
from .common import bad, clean_url, post_info

log = get_logger("tracking")
NEEDS_ATTENTION = {"captcha_required", "not_logged_in", "rate_limited", "unsupported"}
HISTORY_LENGTH = 30
COLUMNS = "id,platform,user_id,label,url,interval_hours,created_at,next_check,last_checked,last_success,last_error"


def now_utc() -> datetime:
    return datetime.now(UTC)


def _next(at: datetime, hours: int, error: str | None = None) -> str | None:
    if not hours or error in NEEDS_ATTENTION:
        return None
    return (at + timedelta(hours=hours)).isoformat()


class Tracker:
    def __init__(self, db: Database, tasks: TaskManager, hub: ExtensionHub):
        self.db = db
        self.tasks = tasks
        self.hub = hub
        self.running: set[int] = set()
        self._loop: asyncio.Task | None = None

    def start(self):
        if self._loop is None:
            self._loop = asyncio.create_task(self._schedule())

    async def stop(self):
        if self._loop:
            self._loop.cancel()
            with suppress(asyncio.CancelledError):
                await self._loop
            self._loop = None

    async def _schedule(self):
        while True:
            await asyncio.sleep(60)
            try:
                await self.check_due()
            except Exception:
                log.exception("Account checks failed")

    async def check_due(self):
        # Do not wake Chrome, enqueue a catch-up backlog, or resume a paused queue.
        if not self.hub.online:
            return
        with self.db.lock:
            rows = self.db.conn.execute(
                "SELECT id FROM tracked_accounts WHERE next_check<=? AND interval_hours>0 ORDER BY next_check",
                (now_utc().isoformat(),),
            ).fetchall()
        for row in rows:
            account_id = row["id"]
            if account_id in self.running or not self.hub.online:
                continue
            try:
                # Re-read the schedule after awaiting any preceding checks.
                info = self.get(account_id)
                queue = self.tasks.status().get(info["platform"], {})
                if not info["next_check"] or info["next_check"] > now_utc().isoformat():
                    continue
                if any(queue.get(k) for k in ("paused_for_s", "budget_wait_s", "running", "pending")):
                    continue
                await self.check(account_id)
            except SocialLensError:
                # Recorded per account. One blocked site must not stop other platforms.
                continue

    def add(self, platform: str, user_id: str, label: str, url: str | None, hours: int, token: str | None):
        at = now_utc()
        with self.db.lock, self.db.conn as conn:
            cur = conn.execute(
                """INSERT INTO tracked_accounts(platform,user_id,label,url,interval_hours,created_at,next_check,navigation_token)
                   VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(platform,user_id) DO NOTHING""",
                (platform, user_id, label or user_id, clean_url(url), hours, at.isoformat(), _next(at, hours),
                 token if platform == "xiaohongshu" else None),
            )
            row = conn.execute("SELECT id FROM tracked_accounts WHERE platform=? AND user_id=?", (platform, user_id)).fetchone()
            return {**self.get(row["id"]), "created": cur.rowcount == 1}

    def _public(self, row) -> dict:
        if row is None:
            raise SocialLensError(ErrorCode.NOT_FOUND, "Account is not being tracked")
        return {**row, "running": row["id"] in self.running}

    def accounts(self) -> list[dict]:
        with self.db.lock:
            rows = self.db.conn.execute(
                f"""SELECT {COLUMNS}, (SELECT json_remove(body, '$.items') FROM tracking_runs
                    WHERE account_id=tracked_accounts.id ORDER BY id DESC LIMIT 1) AS last_run
                    FROM tracked_accounts ORDER BY id DESC"""
            ).fetchall()
        return [{**self._public(row), "last_run": json.loads(row["last_run"]) if row["last_run"] else None} for row in rows]

    def get(self, account_id: int, *, checks: int = 0) -> dict:
        with self.db.lock:
            row = self.db.conn.execute(f"SELECT {COLUMNS} FROM tracked_accounts WHERE id=?", (account_id,)).fetchone()
            item = self._public(row)
            if checks:
                runs = self.db.conn.execute(
                    "SELECT body FROM tracking_runs WHERE account_id=? ORDER BY id DESC LIMIT ?", (account_id, checks)
                ).fetchall()
                item["runs"] = [json.loads(run["body"]) for run in runs]
            return item

    def update(self, account_id: int, label: str | None, hours: int | None) -> dict:
        with self.db.lock, self.db.conn as conn:
            old = self.get(account_id)
            if hours is not None:
                conn.execute("UPDATE tracked_accounts SET interval_hours=?, next_check=? WHERE id=?",
                             (hours, _next(now_utc(), hours, old["last_error"]), account_id))
            if label:
                conn.execute("UPDATE tracked_accounts SET label=? WHERE id=?", (label, account_id))
            return self.get(account_id)

    def remove(self, account_id: int):
        if account_id in self.running:
            raise bad("Wait for the current check to finish")
        with self.db.lock, self.db.conn as conn:
            self.get(account_id)
            conn.execute("DELETE FROM tracking_runs WHERE account_id=?", (account_id,))
            conn.execute("DELETE FROM tracked_posts WHERE account_id=?", (account_id,))
            conn.execute("DELETE FROM tracked_accounts WHERE id=?", (account_id,))

    async def check(self, account_id: int) -> dict:
        if account_id in self.running:
            raise bad("This account is already being checked")
        info = self.get(account_id)
        platform = info["platform"]
        params = {"id": info["user_id"]}
        with self.db.lock:
            token = self.db.conn.execute("SELECT navigation_token FROM tracked_accounts WHERE id=?", (account_id,)).fetchone()[0]
        if token:
            params["xsec_token"] = token
        self.running.add(account_id)
        try:
            self.tasks.note_context(platform, "tracking")
            task = await self.tasks.run(platform, "get_user_posts", params)
            result = task.result
            if not isinstance(result, dict) or not isinstance(result.get("items"), list):
                raise SocialLensError(ErrorCode.PARSE_ERROR)
            posts = {}
            for post in result["items"]:
                if isinstance(post, dict) and post.get("id"):
                    posts.setdefault(str(post["id"]), post)
            items = list(posts.values())
            if items:
                self.db.upsert_items("posts", platform, items)
                self.db.save_query(platform, "get_user_posts", {"id": info["user_id"]}, "posts", items,
                                   source="tracking", task_id=task.id)
            return self._record(account_id, items, more=bool(result.get("cursor")))
        except SocialLensError as e:
            self._record(account_id, [], error=e.code.value)
            raise SocialLensError(e.code, "Account check failed") from e
        except Exception as e:
            self._record(account_id, [], error="internal")
            raise SocialLensError(ErrorCode.INTERNAL, "Account check failed") from e
        finally:
            self.running.discard(account_id)

    def _record(self, account_id: int, posts: list[dict], *, more=False, error: str | None = None) -> dict:
        at = now_utc()
        stamp = at.isoformat()
        with self.db.lock, self.db.conn as conn:
            hours = self.get(account_id)["interval_hours"]
            baseline = not conn.execute("SELECT 1 FROM tracked_posts WHERE account_id=? LIMIT 1", (account_id,)).fetchone()
            seen = {}
            if posts:
                ids = [str(p["id"]) for p in posts]
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start + 500]
                    marks = ",".join("?" for _ in chunk)
                    for row in conn.execute(
                        f"SELECT post_id,metrics,seen_at FROM tracked_posts WHERE account_id=? AND post_id IN ({marks})",
                        (account_id, *chunk),
                    ):
                        seen[row["post_id"]] = (json.loads(row["metrics"]), row["seen_at"])
            items = []
            for p in posts:
                post = post_info(p)
                previous, previous_at = seen.get(post["id"], (None, None))
                # Missing metrics and a post leaving the first page are not losses.
                delta = {k: value - previous[k] for k, value in post["metrics"].items()
                         if previous is not None and k in previous and value != previous[k]}
                state = "baseline" if baseline else "new" if previous is None else "changed" if delta else "unchanged"
                items.append({**post, "state": state, "delta": delta, "previous_at": previous_at})
            conn.executemany(
                """INSERT INTO tracked_posts(account_id,post_id,metrics,seen_at) VALUES(?,?,?,?)
                   ON CONFLICT(account_id,post_id) DO UPDATE SET metrics=excluded.metrics,seen_at=excluded.seen_at""",
                [(account_id, it["id"], json.dumps(it["metrics"]), stamp) for it in items],
            )
            run = {
                "checked_at": stamp, "error": error, "baseline": bool(baseline and items), "has_more": more,
                "count": len(items), "new": sum(r["state"] == "new" for r in items),
                "changed": sum(r["state"] == "changed" for r in items), "items": items,
            }
            conn.execute("INSERT INTO tracking_runs(account_id,body) VALUES(?,?)", (account_id, json.dumps(run, ensure_ascii=False)))
            conn.execute(
                """DELETE FROM tracking_runs WHERE account_id=? AND id NOT IN
                   (SELECT id FROM tracking_runs WHERE account_id=? ORDER BY id DESC LIMIT ?)""",
                (account_id, account_id, HISTORY_LENGTH),
            )
            conn.execute(
                """UPDATE tracked_accounts SET last_checked=?,last_error=?,next_check=?,
                   last_success=COALESCE(?,last_success) WHERE id=?""",
                (stamp, error, _next(at, hours, error), None if error else stamp, account_id),
            )
        return run
