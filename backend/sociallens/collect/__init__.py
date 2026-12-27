"""Multi-page collection: one task that pages through a list action until `limit` items, the
site's end of list, `max_pages`, or an error. Each page is an ordinary platform task, so the
per-platform interval and page-load budget apply; a failure after N pages keeps the N pages
(status done, result.stopped_by = "error", result.error filled) instead of losing them.

Task.action = "collect"; task.result while running / when done:
  {"action", "params", "limit", "max_pages", "items": [...], "count", "total", "pages", "complete",
   "pagination_exhausted", "count_comparison", "stopped_by", "error": {...} | null, "kind"}
"""

from __future__ import annotations

import asyncio
from typing import Any

from ..logging_setup import get_logger
from ..models.errors import ErrorCode, SocialLensError
from ..models.task import Task, TaskStatus
from ..platforms.base import LIST_ACTIONS
from ..platforms.registry import PlatformRegistry
from ..storage.db import Database
from ..tasks.manager import TaskManager

log = get_logger("collect")

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
DEFAULT_MAX_PAGES = 20
MAX_PAGES_CAP = 100


def compare_count(count: int, post_total: int | None, list_total: int | None) -> str:
    totals = {n for n in (post_total, list_total) if type(n) is int and n >= 0}
    if not totals:
        return "unknown"
    if len(totals) > 1:
        return "conflicting_totals"
    total = totals.pop()
    if count == total:
        return "matches_reported"
    return "below_reported" if count < total else "above_reported"


class CollectManager:
    def __init__(self, registry: PlatformRegistry, tasks: TaskManager, db: Database) -> None:
        self.registry = registry
        self.tasks = tasks
        self.db = db
        self._running: dict[str, asyncio.Task] = {}

    async def start(
        self,
        platform: str,
        action: str,
        params: dict[str, Any],
        limit: int | None,
        max_pages: int | None,
        *,
        stop_at_cached: bool = False,
        since_time: str | None = None,
        post_total: int | None = None,
    ) -> Task:
        adapter = self.registry.get(platform)
        if adapter is None:
            raise SocialLensError(ErrorCode.UNKNOWN_PLATFORM, f"unknown platform: {platform}")
        if action not in LIST_ACTIONS:
            raise SocialLensError(ErrorCode.BAD_REQUEST, f"collect supports list actions only: {', '.join(LIST_ACTIONS)}")
        if adapter.capability(action) is None:
            raise SocialLensError(ErrorCode.UNSUPPORTED, f"{platform} does not support {action}")
        limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
        max_pages = max(1, min(int(max_pages or DEFAULT_MAX_PAGES), MAX_PAGES_CAP))
        clean = {k: v for k, v in params.items() if v is not None and k != "cursor"}
        task = Task(
            platform=platform,
            action="collect",
            params={"action": action, "params": clean, "limit": limit, "max_pages": max_pages, "stop_at_cached": stop_at_cached, "since_time": since_time},
            strategy="backend",
            timeout_ms=3600_000,
        )
        task.result = {
            "action": action,
            "params": clean,
            "limit": limit,
            "max_pages": max_pages,
            "items": [],
            "count": 0,
            "total": None,
            "post_total": post_total,
            "pages": 0,
            "pagination_exhausted": False,
            "count_comparison": "unknown",
            "complete": False,
            "stopped_by": None,
            "error": None,
            "kind": LIST_ACTIONS[action],
            "skipped_cached": 0,
            "skipped_older": 0,
        }
        self.tasks.register(task, cancel=lambda: self._cancel(task.id))
        self._running[task.id] = asyncio.create_task(self._run(task))
        return task

    async def wait(self, task: Task, timeout_s: float) -> Task:
        await self.tasks.wait(task.id, timeout_s)
        return task

    def list(self, platform: str | None, limit: int, trim: bool = False) -> list[Task]:
        return self.tasks.list(platform, None, limit, action="collect", trim=trim)

    async def _cancel(self, task_id: str) -> None:
        t = self._running.get(task_id)
        if t and not t.done():
            t.cancel()

    async def _run(self, task: Task) -> None:
        r = task.result
        platform, action, params = task.platform, r["action"], dict(r["params"])
        seen: set[str] = set()
        cursor: str | None = None
        stop_at_cached = bool(task.params.get("stop_at_cached"))
        since_time: str | None = task.params.get("since_time")
        cached_streak = 0
        older_streak = 0
        try:
            task.status = TaskStatus.RUNNING
            self.tasks.save(task)
            while True:
                self.tasks.note_context(platform, "collect")
                page = await self.tasks.run(platform, action, {**params, **({"cursor": cursor} if cursor else {})})
                data = page.result if isinstance(page.result, dict) else {}
                r["pages"] += 1
                if data.get("kind"):
                    r["kind"] = data["kind"] if data["kind"] != "topics" else None
                page_items = data.get("items") or []
                cached_ids: set[str] = set()
                if stop_at_cached and r["kind"] and page_items:
                    page_ids = [str(it.get("id")) for it in page_items if isinstance(it, dict) and it.get("id") is not None]
                    cached_ids = self.db.cached_item_ids(r["kind"], platform, page_ids)
                page_added = 0
                page_cached = 0
                page_older = 0
                for it in page_items:
                    key = str(it.get("id")) if isinstance(it, dict) and it.get("id") is not None else None
                    if key is not None and key in seen:
                        continue
                    if key is not None:
                        seen.add(key)
                    if stop_at_cached and key is not None and key in cached_ids:
                        r["skipped_cached"] += 1
                        page_cached += 1
                        cached_streak += 1
                        continue
                    pub = it.get("publish_time") if isinstance(it, dict) else None
                    if since_time and isinstance(pub, str) and pub and pub < since_time:
                        r["skipped_older"] += 1
                        page_older += 1
                        older_streak += 1
                        continue
                    cached_streak = 0
                    older_streak = 0
                    r["items"].append(it)
                    page_added += 1
                    if len(r["items"]) >= r["limit"]:
                        break
                r["count"] = len(r["items"])
                # Some sites only include the list total on the first page.
                if data.get("total") is not None:
                    r["total"] = data["total"]
                cursor = data.get("cursor")
                if r["count"] >= r["limit"]:
                    r["stopped_by"] = "limit"
                elif not cursor:
                    r["stopped_by"] = "no_more"
                    r["pagination_exhausted"] = True
                elif not page_items:
                    r["stopped_by"] = "empty_page"
                elif r["pages"] >= r["max_pages"]:
                    r["stopped_by"] = "max_pages"
                elif stop_at_cached and (cached_streak >= 3 or (page_cached > 0 and page_added == 0)):
                    r["stopped_by"] = "cached"
                elif since_time and (older_streak >= 3 or (page_older > 0 and page_added == 0)):
                    r["stopped_by"] = "since_time"
                # A site may stop returning pages after a small visible sample.
                # Even matching totals do not establish that all replies were expanded.
                r["count_comparison"] = compare_count(r["count"], r["post_total"], r["total"])
                r["complete"] = bool(
                    r["pagination_exhausted"] and r["count_comparison"] == "matches_reported"
                    and not r["skipped_cached"] and not r["skipped_older"]
                )
                self.tasks.save(task)
                if r["stopped_by"]:
                    break
            self._cache(platform, r)
            if r["kind"] and r["items"]:
                r["query_id"] = self.db.save_query(platform, action, params, r["kind"], r["items"], source="collect", task_id=task.id)
            self.tasks.finish(task, TaskStatus.DONE, result=r)
            log.info("collect finished", task_id=task.id, platform=platform, action=action, count=r["count"], pages=r["pages"], stopped_by=r["stopped_by"])
        except asyncio.CancelledError:
            r["complete"] = False
            r["stopped_by"] = "cancelled"
            self._cache(platform, r)
            self.tasks.finish(task, TaskStatus.CANCELLED, result=r, error={"code": "cancelled", "message": "cancelled by client"})
        except SocialLensError as e:
            r["complete"] = False
            # Keep what was collected: the task is done with a partial result, the error is in it.
            r["stopped_by"], r["error"] = "error", e.to_dict()
            self._cache(platform, r)
            if r["items"]:
                self.tasks.finish(task, TaskStatus.DONE, result=r)
            else:
                self.tasks.finish(task, TaskStatus.FAILED, result=r, error=e.to_dict())
            log.warning("collect stopped by error", task_id=task.id, page=r["pages"] + 1, code=e.raw_code, message=e.message, kept=r["count"])
        except Exception as e:  # noqa: BLE001
            r["complete"] = False
            r["stopped_by"], r["error"] = "error", {"code": ErrorCode.INTERNAL, "message": repr(e)}
            self.tasks.finish(task, TaskStatus.FAILED if not r["items"] else TaskStatus.DONE, result=r, error=None if r["items"] else r["error"])
            log.error("collect crashed", task_id=task.id, error=repr(e))
        finally:
            self._running.pop(task.id, None)

    def _cache(self, platform: str, r: dict[str, Any]) -> None:
        if r.get("kind") and r["items"]:
            try:
                self.db.upsert_items(r["kind"], platform, r["items"])
            except Exception as e:  # noqa: BLE001
                log.warning("collect cache write failed", error=repr(e))
