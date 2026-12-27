"""Last observed outcome of public platform actions, independent of the cheap scheduled probe.

Only counts, times and stable codes enter SQLite. A bounded, process-local cache
compares adjacent pages without retaining cursor strings or any account content.
"""

from __future__ import annotations

import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime

from .. import __version__
from ..models.errors import ErrorCode
from ..models.task import Task, TaskStatus
from ..platforms.base import LIST_ACTIONS
from ..platforms.registry import PlatformRegistry
from ..storage.db import Database

_KNOWN_ERRORS = frozenset(code.value for code in ErrorCode)
BLOCKED = {"extension_offline", "not_logged_in", "captcha_required", "rate_limited"}
STATES = ("ok", "blocked", "failed", "unverified", "skipped", "untested", "previous_version")
_MAX_CURSORS = 256
_MAX_IDS = 4000
_TTL = 30 * 60
# The trending route returns a list but does not accept a cursor.
_PAGED = frozenset(LIST_ACTIONS) - {"get_trending"}


@dataclass(frozen=True)
class Read:
    platform: str
    action: str
    stage: str
    scope: int
    previous: frozenset[int] | None = None


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_id(row: dict) -> bool:
    value = row.get("id")
    return (isinstance(value, (str, int)) and not isinstance(value, bool)
            and str(value).strip().lower() not in ("", "none", "null", "undefined"))


def _readable(row: dict, action: str) -> bool:
    if action in ("get_comments", "get_replies"):
        return _text(row.get("content"))
    if action == "get_transcript":
        return _text(row.get("text"))
    if action == "get_post":
        return _has_id(row) and (any(_text(row.get(k)) for k in ("title", "content"))
                                or any(isinstance(item, dict) and _text(item.get("url")) for item in row.get("media") or []))
    if action == "get_user":
        return _has_id(row) and any(_text(row.get(k)) for k in ("name", "bio", "avatar_url"))
    return _has_id(row) or _text(row.get("title")) or _text(row.get("name"))


def classify_failure(code: str) -> str:
    if code in BLOCKED:
        return "blocked"
    if code in ("not_found", "cursor_expired", "bad_request"):
        return "unverified"
    return "failed"


class ActionEvidence:
    def __init__(self, db: Database, registry: PlatformRegistry):
        self.db = db
        self.registry = registry
        self._pending: dict[str, Read] = {}
        self._pages: OrderedDict[tuple, tuple[float, frozenset[int]]] = OrderedDict()

    def begin(self, platform: str, action: str, params: dict, parse: bool) -> Read | None:
        adapter = self.registry.get(platform)
        cap = adapter.capability(action) if adapter else None
        if not parse or not cap or cap.internal or platform.startswith("_"):
            return None
        stage = "single"
        previous = None
        scope = hash(tuple(str(params.get(k) or "") for k in ("post_id", "id", "comment_id", "keyword", "mode", "order")))
        if action in _PAGED:
            cursor = params.get("cursor")
            stage = "next" if cursor else "first"
            if cursor:
                record = self._pages.get((platform, action, scope, hash(str(cursor))))
                if record and time.monotonic() - record[0] <= _TTL:
                    previous = record[1]
        return Read(platform, action, stage, scope, previous)

    def queued(self, task: Task, read: Read | None):
        if read:
            self._pending[task.id] = read

    def finish(self, task: Task):
        read = self._pending.pop(task.id, None)
        if read is None or task.status == TaskStatus.CANCELLED:
            return
        if task.status == TaskStatus.DONE:
            self.measure(read, task.result)
        else:
            self.failure(read, (task.error or {}).get("code"))

    def failure(self, read: Read | None, code: str | None):
        if read and code != "cancelled":
            safe = str(code) if isinstance(code, str) and code in _KNOWN_ERRORS else "internal"
            return self.save(read, classify_failure(safe), safe)

    def measure(self, read: Read, result) -> dict:
        data = result if isinstance(result, dict) else {}
        if read.stage != "single" and not isinstance(data.get("items"), list):
            return self.save(read, "failed", "invalid_result")
        rows = data.get("items", [data] if data else [])
        if not isinstance(rows, list):
            return self.save(read, "failed", "invalid_result")
        valid = [r for r in rows if isinstance(r, dict) and _readable(r, read.action)]
        ids = frozenset(hash(str(r["id"])) for r in valid if _has_id(r))
        if read.action in _PAGED and data.get("cursor"):
            key = (read.platform, read.action, read.scope, hash(str(data["cursor"])))
            # A blank comment can acquire text on a later page. Its ID still isn't new.
            seen = frozenset(hash(str(r["id"])) for r in rows if isinstance(r, dict) and _has_id(r))
            combined = seen | (read.previous or frozenset())
            if len(combined) <= _MAX_IDS and valid and all(_has_id(r) for r in valid) and (
                read.stage == "first" or read.previous is not None
            ):
                self._pages[key] = time.monotonic(), combined
                self._pages.move_to_end(key)
                while len(self._pages) > _MAX_CURSORS:
                    self._pages.popitem(last=False)
            else:
                self._pages.pop(key, None)
        new_items = len(ids - read.previous) if read.previous is not None else None
        code = None
        if not rows:
            code = "empty"
        elif not valid:
            code = "no_text" if read.action in ("get_comments", "get_replies", "get_transcript") else "no_data"
        elif read.stage == "next":
            if read.previous is None:
                code = "no_baseline"
            elif not ids:
                code = "missing_ids"
            elif not new_items:
                code = "no_new_items"
        return self.save(read, "unverified" if code else "ok", code, len(rows), len(valid), new_items)

    def save(self, read: Read, state: str, code: str | None = None, items: int | None = None,
             readable: int | None = None, new_items: int | None = None) -> dict:
        now = datetime.now(UTC).isoformat()
        row = {"platform": read.platform, "action": read.action, "stage": read.stage, "state": state,
               "code": code, "checked_at": now, "version": __version__, "items": items, "readable": readable,
               "new_items": new_items, "last_ok_at": now if state == "ok" else None,
               "last_ok_version": __version__ if state == "ok" else None}
        with self.db.lock, self.db.conn as conn:
            conn.execute("""
                INSERT INTO action_evidence(platform,action,stage,state,code,checked_at,version,items,readable,
                                            new_items,last_ok_at,last_ok_version)
                VALUES(:platform,:action,:stage,:state,:code,:checked_at,:version,:items,:readable,
                       :new_items,:last_ok_at,:last_ok_version)
                ON CONFLICT(platform,action,stage) DO UPDATE SET
                  state=excluded.state,code=excluded.code,checked_at=excluded.checked_at,version=excluded.version,
                  items=excluded.items,readable=excluded.readable,new_items=excluded.new_items,
                  last_ok_at=COALESCE(excluded.last_ok_at,action_evidence.last_ok_at),
                  last_ok_version=COALESCE(excluded.last_ok_version,action_evidence.last_ok_version)
            """, row)
        return row

    def summary(self, platform: str | None = None) -> dict:
        with self.db.lock:
            stored = {(r["platform"], r["action"], r["stage"]): dict(r)
                      for r in self.db.conn.execute("SELECT * FROM action_evidence")}
        platforms = {}
        totals = Counter({s: 0 for s in STATES})
        for adapter in self.registry.all():
            if platform and adapter.id != platform:
                continue
            checks = []
            for action, cap in adapter.capabilities.items():
                if cap.internal:
                    continue
                for stage in (("first", "next") if action in _PAGED else ("single",)):
                    row = stored.get((adapter.id, action, stage))
                    if row is None:
                        row = {"platform": adapter.id, "action": action, "stage": stage, "state": "untested",
                               "code": None, "checked_at": None, "version": None, "items": None, "readable": None,
                               "new_items": None, "last_ok_at": None, "last_ok_version": None}
                    elif row["version"] != __version__:
                        row["previous_state"] = row["state"]
                        row["state"] = "previous_version"
                    checks.append(row)
            counts = Counter(r["state"] for r in checks)
            totals.update(counts)
            platforms[adapter.id] = {"name": adapter.name, "checks": checks, "summary": dict(counts, total=len(checks))}
        return {"version": __version__, "platforms": platforms, "summary": dict(totals, total=sum(totals.values()))}
