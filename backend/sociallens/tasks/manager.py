"""Per-platform task queues with rate limiting.

Every data fetch is a Task: REST creates it, a per-platform worker dispatches it to the
extension one at a time with the platform's rate limit, the adapter parses the raw result.
"""

from __future__ import annotations

import asyncio
from collections import Counter, deque
from datetime import datetime, timezone
import math
import random
import time
from typing import Any, Awaitable, Callable

from ..logging_setup import get_logger
from ..models.errors import ErrorCode, SocialLensError
from ..models.task import Task, TaskStatus
from ..platforms.base import Capability
from ..platforms.registry import PlatformRegistry
from ..storage.db import Database
from ..ws.hub import ExtensionHub
from .evidence import ActionEvidence

log = get_logger("task")

# Actions every platform tab can execute without declaring them (see extension/src/page).
GENERIC_ACTIONS: dict[str, Capability] = {
    "echo": Capability("echo", "call", "Round-trip through the platform tab", 15000),
    "fetch": Capability("fetch", "call", "fetch(url) inside the page with the page's cookies", 30000),
    "wait_capture": Capability("wait_capture", "call", "Wait for a captured response whose URL matches a pattern", 30000),
    "read_global": Capability("read_global", "call", "Read a JSON-serialisable window.* global", 10000),
    "navigate": Capability("navigate", "navigate", "Open params.url in a temporary tab; return the first captured response matching params.capture_pattern, or run params.page_action there", 45000),
    "scroll_capture": Capability("scroll_capture", "call", "Scroll the page (or params.scroll_selector) until a new response matching params.pattern is captured", 30000),
    "dom_probe": Capability("dom_probe", "call", "Dev: page title, visibility, scrollable containers, recent captured URLs", 10000),
    "list_captures": Capability("list_captures", "call", "Dev: every captured response matching params.pattern (url, ts, size; params.body_chars adds a body head)", 10000),
    "find_scripts": Capability("find_scripts", "call", "Inline JSON script/code blocks whose text contains params.contains (server-rendered state)", 15000),
    "read_element": Capability("read_element", "call", "Read a DOM element (params.selector) text/attr, decode json | uri-json", 15000),
    "click": Capability("click", "call", "Click a DOM element (params.selector); the site's own handlers run", 15000),
    "type": Capability("type", "call", "Type params.text into params.selector like a user; params.submit presses Enter", 15000),
}


HISTORY_S = 3600.0  # how much dispatch history a queue keeps for risk evidence
STUCK_MIN_TIMEOUTS = 2


def diagnose(unreached: list[dict[str, Any]], online: bool) -> dict[str, Any] | None:
    """The one failure mode that looks like "everything is broken" but is Chrome itself: the
    extension's service worker keeps answering (online, pongs), yet page-level tasks time out
    without their tab ever answering. That is Chrome refusing to load new tabs (a known state
    after too many tabs piled up); the fix is to quit and reopen Chrome, not to debug code."""
    if not online or len(unreached) < STUCK_MIN_TIMEOUTS:
        return None
    return {
        "chrome_stuck": {
            "since": unreached[0]["at"],
            "tasks": len(unreached),
            "platforms": sorted({u["platform"] for u in unreached}),
            "hint": "扩展后台在线，但页面任务的标签页始终没有加载：多半是 Chrome 卡住了。完全退出 Chrome（包括托盘）再重开。",
            "hint_en": "The extension is online but the tabs of page-level tasks never answered: Chrome is most likely stuck. Quit Chrome completely (tray too) and reopen it.",
        }
    }


class _PlatformQueue:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[Task] = asyncio.Queue()
        self.worker: asyncio.Task | None = None
        self.last_dispatch: float = 0.0
        self.action_last_dispatch: dict[str, float] = {}
        self.paused_until: float = 0.0
        self.pause_reason: ErrorCode | None = None
        self.running: Task | None = None
        self.page_loads: deque[float] = deque()  # monotonic times of recent fresh page loads
        self.action_page_loads: dict[str, deque[float]] = {}
        self.budget_wait_until: float = 0.0
        # Evidence for the risk-event log (see record_risk): what this queue sent the site in the
        # last hour, which callers were active, and when it was last hit.
        self.dispatches: deque[tuple[float, str, bool]] = deque()  # (monotonic, action, page_load)
        self.contexts: deque[tuple[float, str]] = deque()  # (monotonic, tag) e.g. multi_search / health / collect
        self.risk_hits: deque[float] = deque()

    def note_dispatch(self, action: str, page_load: bool) -> None:
        now = time.monotonic()
        self.dispatches.append((now, action, page_load))
        while self.dispatches and self.dispatches[0][0] < now - HISTORY_S:
            self.dispatches.popleft()

    def note_context(self, tag: str) -> None:
        now = time.monotonic()
        self.contexts.append((now, tag))
        while self.contexts and self.contexts[0][0] < now - HISTORY_S:
            self.contexts.popleft()

    def evidence(self) -> dict[str, Any]:
        """Traffic this queue produced before now: page loads and tasks in the last 10 / 60 min,
        actions, the tightest gap between dispatches, active callers, time since the last hit."""
        now = time.monotonic()
        last10 = [d for d in self.dispatches if d[0] >= now - 600]
        last60 = [d for d in self.dispatches if d[0] >= now - HISTORY_S]
        gaps = [b[0] - a[0] for a, b in zip(last10, last10[1:])]
        return {
            "page_loads_10m": sum(1 for d in last10 if d[2]),
            "page_loads_60m": sum(1 for d in last60 if d[2]),
            "tasks_10m": len(last10),
            "tasks_60m": len(last60),
            "actions_60m": dict(Counter(d[1] for d in last60)),
            "min_gap_s_10m": round(min(gaps), 1) if gaps else None,
            "contexts_10m": sorted({c[1] for c in self.contexts if c[0] >= now - 600}),
            "since_last_hit_s": round(now - self.risk_hits[-1]) if self.risk_hits else None,
            "hits_24h": sum(1 for t in self.risk_hits if t >= now - 86400),
        }

    def prune_page_loads(self, window_s: float) -> None:
        cutoff = time.monotonic() - window_s
        while self.page_loads and self.page_loads[0] < cutoff:
            self.page_loads.popleft()

    def prune_action_page_loads(self, action: str, window_s: float) -> deque[float]:
        dq = self.action_page_loads.setdefault(action, deque())
        cutoff = time.monotonic() - window_s
        while dq and dq[0] < cutoff:
            dq.popleft()
        return dq

    def status(self) -> dict[str, Any]:
        now = time.monotonic()
        paused_for = round(self.paused_until - now, 1) if self.paused_until > now else 0
        return {
            "pending": self.queue.qsize(),
            "running": self.running.id if self.running else None,
            "page_loads_in_window": len(self.page_loads),
            "budget_wait_s": max(0.0, round(self.budget_wait_until - now, 1)),
            "paused_for_s": paused_for,
            "pause_reason": self.pause_reason.value if paused_for > 0 and self.pause_reason else None,
        }


class TaskManager:
    def __init__(
        self,
        hub: ExtensionHub,
        registry: PlatformRegistry,
        db: Database,
        default_timeout_s: float,
        pause_on_rate_limit_s: float,
        proxy: str | None = None,
        traces: Any = None,
    ):
        self.hub = hub
        self.registry = registry
        self.db = db
        self.evidence = ActionEvidence(db, registry)
        self.default_timeout_s = default_timeout_s
        self.pause_on_rate_limit_s = pause_on_rate_limit_s
        self.proxy = proxy
        self.traces = traces
        self._queues: dict[str, _PlatformQueue] = {}
        self._unreached: list[dict[str, Any]] = []  # page-level timeouts whose tab never answered
        self._tasks: dict[str, Task] = {}
        self._done: dict[str, asyncio.Event] = {}
        self._external_cancel: dict[str, Callable[[], Awaitable[None]]] = {}

    # ---- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        for adapter in self.registry.all_including_system():
            self._ensure_queue(adapter.id)

    async def stop(self) -> None:
        for q in self._queues.values():
            if q.worker:
                q.worker.cancel()
        await asyncio.gather(*(q.worker for q in self._queues.values() if q.worker), return_exceptions=True)

    def _ensure_queue(self, platform: str) -> _PlatformQueue:
        q = self._queues.get(platform)
        if q is None:
            q = _PlatformQueue()
            q.worker = asyncio.create_task(self._worker(platform, q), name=f"worker:{platform}")
            self._queues[platform] = q
        return q

    def status(self) -> dict[str, Any]:
        return {pid: q.status() for pid, q in self._queues.items()}

    def diagnosis(self) -> dict[str, Any] | None:
        """See diagnose(): non-None while Chrome looks stuck; clears on the next page task that answers."""
        return diagnose(self._unreached, self.hub.online)

    def note_context(self, platform: str, tag: str) -> None:
        """Tag the platform's traffic with the caller (multi_search / health / collect) for risk evidence."""
        self._ensure_queue(platform).note_context(tag)

    def record_risk(self, task: Task, q: _PlatformQueue, err: SocialLensError) -> dict[str, Any]:
        """Append a risk event (captcha / rate limit) with the traffic that preceded it. Pure
        bookkeeping: nothing changes behaviour, the point is to learn the sites' thresholds."""
        ev = {
            "platform": task.platform,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "code": err.raw_code,
            "message": err.code.value if task._verification else err.message[:300],
            "action": task.action,
            "strategy": task.strategy,
            "page_load": self._is_page_load(task),
            "task_id": task.id,
            **q.evidence(),
        }
        q.risk_hits.append(time.monotonic())
        self.db.save_risk_event(ev)
        log.warning("risk event recorded", **{k: v for k, v in ev.items() if k not in ("message", "actions_60m")})
        return ev

    def _paused_error(self, platform: str, q: _PlatformQueue, now: float) -> SocialLensError:
        remaining = max(1, math.ceil(q.paused_until - now))
        code = q.pause_reason or ErrorCode.RATE_LIMITED
        hint = (
            f"handle the captcha or rate limit on {platform} in Chrome, "
            f"then call POST /api/v1/{platform}/resume (or MCP `resume`), or wait ~{remaining}s"
        )
        return SocialLensError(
            code,
            f"{platform} queue is paused ({code.value}) for another {remaining}s",
            details={"retry_after_s": remaining, "hint": hint},
            hint=hint,
        )

    def resume(self, platform: str) -> None:
        """Clear a rate-limit / captcha pause after the user dealt with it in the browser."""
        q = self._queues.get(platform)
        if q:
            q.paused_until = 0.0
            q.pause_reason = None

    # ---- submission --------------------------------------------------------

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id) or self.db.get_task(task_id)

    def list(self, platform: str | None, status: str | None, limit: int = 100, action: str | None = None, trim: bool = False) -> list[Task]:
        return self.db.list_tasks(platform, status, limit, action=action, trim=trim)

    async def submit(self, platform: str, action: str, params: dict[str, Any], timeout_s: float | None = None, parse: bool = True, *, verification: bool = False) -> Task:
        # Capture the original cursor before an adapter replaces it with tab-specific parameters.
        read = None if verification else self.evidence.begin(platform, action, params, parse)
        try:
            task = await self._submit(platform, action, params, timeout_s, parse, verification)
        except SocialLensError as error:
            try:
                self.evidence.failure(read, error.code.value)
            except Exception:
                log.exception("could not store action check", platform=platform, action=action)
            raise
        self.evidence.queued(task, read)
        return task

    async def _submit(self, platform: str, action: str, params: dict[str, Any], timeout_s: float | None, parse: bool, verification: bool) -> Task:
        adapter = self.registry.get(platform)
        if adapter is None:
            raise SocialLensError(ErrorCode.UNKNOWN_PLATFORM, f"unknown platform: {platform}")
        cap = adapter.capability(action) or GENERIC_ACTIONS.get(action)
        if cap is None:
            raise SocialLensError(ErrorCode.UNSUPPORTED, f"{platform} does not support {action}")
        timeout_ms = int((timeout_s or cap.timeout_ms / 1000) * 1000)
        built = adapter.build_params(action, await adapter.prepare(action, params))
        strategy = built.pop("_strategy", None) or cap.strategy  # adapters may switch per call (cursor continuation)
        if strategy != "backend" and not self.hub.online:
            raise SocialLensError(ErrorCode.EXTENSION_OFFLINE, "extension is not connected")
        q = self._queues.get(platform)
        if q is not None and q.paused_until > (now := time.monotonic()):
            raise self._paused_error(platform, q, now)
        task = Task(
            platform=platform,
            action=action,
            params=built,
            strategy=strategy,
            timeout_ms=timeout_ms,
            parse=parse,
        )
        task._verification = verification
        self._tasks[task.id] = task
        self._done[task.id] = asyncio.Event()
        self.db.save_task(task)
        self._ensure_queue(platform).queue.put_nowait(task)
        log.info("task queued", task_id=task.id, platform=platform, action=action)
        return task

    async def run(self, platform: str, action: str, params: dict[str, Any], timeout_s: float | None = None, parse: bool = True, *, verification: bool = False) -> Task:
        """Submit and wait for completion. Raises SocialLensError on failure."""
        task = await self.submit(platform, action, params, timeout_s, parse, verification=verification)
        wait_s = task.timeout_ms / 1000 + 5
        try:
            await asyncio.wait_for(self._done[task.id].wait(), timeout=wait_s)
        except asyncio.TimeoutError:
            # A task the caller gave up on must not run later and burn the page-load budget: drop it
            # while it is still queued (a running one is left to finish so its tab stays reusable).
            if task.status == TaskStatus.QUEUED:
                await self.cancel(task.id)
                raise SocialLensError(ErrorCode.TIMEOUT, f"task {task.id} was still queued after {wait_s}s and was cancelled: {self._queue_reason(platform)}")
            raise SocialLensError(ErrorCode.TIMEOUT, f"task {task.id} did not finish in {wait_s}s")
        if task.status == TaskStatus.FAILED and task.error:
            raise SocialLensError(
                task.error.get("code", ErrorCode.INTERNAL),
                task.error.get("message", ""),
                task.error.get("details"),
                hint=task.error.get("hint"),
            )
        return task

    def _queue_reason(self, platform: str) -> str:
        """Why a queued task has not started: page-load budget, a pause, or simply tasks ahead of it."""
        q = self._queues.get(platform)
        adapter = self.registry.get(platform)
        if not q:
            return "no queue for this platform"
        now = time.monotonic()
        ahead = q.queue.qsize()
        if q.paused_until > now:
            return f"the {platform} queue is paused for another {q.paused_until - now:.0f}s ({ahead} tasks ahead)"
        if q.budget_wait_until > now and adapter:
            rate = adapter.rate_limit
            return f"waiting for the page-load budget of {platform} ({rate.page_loads} fresh page loads per {rate.window_s:.0f}s); a slot frees in ~{q.budget_wait_until - now:.0f}s and {ahead} tasks are ahead"
        return f"{ahead} tasks are ahead in the {platform} queue" + (f" (the running one is {q.running.action})" if q.running else "")

    # ---- tasks executed outside the extension queue (downloads) -------------

    def register(self, task: Task, cancel: Callable[[], Awaitable[None]] | None = None) -> None:
        """Track a task that some other component runs (e.g. the download pipeline)."""
        self._tasks[task.id] = task
        self._done[task.id] = asyncio.Event()
        if cancel:
            self._external_cancel[task.id] = cancel
        self.db.save_task(task)

    def save(self, task: Task) -> None:
        task.touch()
        self.db.save_task(task)

    def finish(self, task: Task, status: TaskStatus, result: Any = None, error: dict | None = None) -> None:
        self._external_cancel.pop(task.id, None)
        self._finish(task, status, result, error)

    async def wait(self, task_id: str, timeout_s: float) -> Task:
        task = self._tasks.get(task_id)
        if task is None:
            raise SocialLensError(ErrorCode.NOT_FOUND, f"task {task_id} not found")
        ev = self._done.get(task_id)
        if ev and task.status in (TaskStatus.QUEUED, TaskStatus.RUNNING):
            try:
                await asyncio.wait_for(ev.wait(), timeout=timeout_s)
            except asyncio.TimeoutError:
                pass  # caller reads task.status
        return task

    async def cancel(self, task_id: str) -> Task:
        task = self._tasks.get(task_id)
        if task is None:
            raise SocialLensError(ErrorCode.NOT_FOUND, f"task {task_id} not found")
        if task.status in (TaskStatus.DONE, TaskStatus.FAILED, TaskStatus.CANCELLED):
            return task
        hook = self._external_cancel.pop(task_id, None)
        if hook:
            await hook()
            return task
        if task.status == TaskStatus.RUNNING:
            await self.hub.cancel(task.id)
        self._finish(task, TaskStatus.CANCELLED, error={"code": "cancelled", "message": "cancelled by client"})
        return task

    # ---- worker ------------------------------------------------------------

    async def _worker(self, platform: str, q: _PlatformQueue) -> None:
        while True:
            task = await q.queue.get()
            adapter = self.registry.get(platform)
            rate = adapter.rate_limit if adapter else None
            if task.status == TaskStatus.CANCELLED:
                continue
            if q.paused_until > (now := time.monotonic()):
                self._finish(task, TaskStatus.FAILED, error=self._paused_error(platform, q, now).to_dict())
                continue
            try:
                await self._throttle(q, rate, task)
                if task.status == TaskStatus.CANCELLED:
                    continue
                if q.paused_until > (now := time.monotonic()):
                    self._finish(task, TaskStatus.FAILED, error=self._paused_error(platform, q, now).to_dict())
                    continue
                await self._execute(task, q)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.error("worker error", task_id=task.id, error=repr(e))
                self._finish(task, TaskStatus.FAILED, error={"code": ErrorCode.INTERNAL, "message": repr(e)})

    @staticmethod
    async def _sleep_or_cancel(wait: float, cancel_ev: asyncio.Event | None) -> bool:
        if wait <= 0:
            return bool(cancel_ev and cancel_ev.is_set())
        if cancel_ev is None:
            await asyncio.sleep(wait)
            return False
        try:
            await asyncio.wait_for(cancel_ev.wait(), timeout=wait)
            return True
        except asyncio.TimeoutError:
            return False

    @staticmethod
    def _is_page_load(task: Task) -> bool:
        """A navigate task that opens a fresh document (cursor continuations run in the kept tab)."""
        return task.strategy == "navigate" and task.params.get("_tab") is None and bool(task.params.get("url"))

    async def _throttle(self, q: _PlatformQueue, rate, task: Task | None = None) -> None:
        cancel_ev = self._done.get(task.id) if task is not None else None
        adapter = self.registry.get(task.platform) if task is not None else None
        action_rate = adapter.action_rate_limits.get(task.action) if (adapter is not None and task is not None) else None

        wait_interval = 0.0
        now = time.monotonic()
        if rate and rate.interval_s > 0:
            wait_interval = max(wait_interval, q.last_dispatch + rate.interval_s + random.uniform(0, rate.jitter_s) - now)
        if action_rate and task is not None and action_rate.interval_s > 0:
            last_act = q.action_last_dispatch.get(task.action, 0.0)
            wait_interval = max(wait_interval, last_act + action_rate.interval_s + random.uniform(0, action_rate.jitter_s) - now)
        if wait_interval > 0:
            cancelled = await self._sleep_or_cancel(wait_interval, cancel_ev)
            if cancelled or (task is not None and task.status == TaskStatus.CANCELLED):
                return
        if task is not None and (task.status == TaskStatus.CANCELLED or q.paused_until > time.monotonic()):
            return

        if task is not None and self._is_page_load(task):
            budget_wait = 0.0
            if rate and rate.page_loads > 0:
                q.prune_page_loads(rate.window_s)
                if len(q.page_loads) >= rate.page_loads:
                    budget_wait = max(budget_wait, q.page_loads[0] + rate.window_s - time.monotonic())
            if action_rate and action_rate.page_loads > 0:
                adq = q.prune_action_page_loads(task.action, action_rate.window_s)
                if len(adq) >= action_rate.page_loads:
                    budget_wait = max(budget_wait, adq[0] + action_rate.window_s - time.monotonic())
            if budget_wait > 0:
                q.budget_wait_until = time.monotonic() + budget_wait
                log.warning(
                    "page-load budget reached, task waits",
                    platform=task.platform,
                    action=task.action,
                    task_id=task.id,
                    wait_s=round(budget_wait, 1),
                )
                try:
                    await self._sleep_or_cancel(budget_wait, cancel_ev)
                finally:
                    q.budget_wait_until = 0.0
                if task.status == TaskStatus.CANCELLED or q.paused_until > time.monotonic():
                    return
                if rate and rate.page_loads > 0:
                    q.prune_page_loads(rate.window_s)
                if action_rate and action_rate.page_loads > 0:
                    q.prune_action_page_loads(task.action, action_rate.window_s)
            if task.status == TaskStatus.CANCELLED or q.paused_until > time.monotonic():
                return
            ts = time.monotonic()
            if rate and rate.page_loads > 0:
                q.page_loads.append(ts)
            if action_rate and action_rate.page_loads > 0:
                q.action_page_loads.setdefault(task.action, deque()).append(ts)

    async def _execute(self, task: Task, q: _PlatformQueue) -> None:
        adapter = self.registry.get(task.platform)
        task.status = TaskStatus.RUNNING
        task.touch()
        q.running = task
        now_m = time.monotonic()
        q.last_dispatch = now_m
        q.action_last_dispatch[task.action] = now_m
        q.note_dispatch(task.action, self._is_page_load(task))
        self.db.save_task(task)
        log.info("task dispatched", task_id=task.id, platform=task.platform, action=task.action, strategy=task.strategy)
        started = time.monotonic()
        try:
            cap = adapter.capability(task.action) if adapter else None
            if task.strategy == "backend" and adapter is not None:
                try:
                    raw = await adapter.fetch_backend(task.action, task.params, proxy=self.proxy)
                except SocialLensError as be:
                    can_fallback = (
                        be.code in (ErrorCode.NOT_LOGGED_IN, ErrorCode.RATE_LIMITED, ErrorCode.EXTENSION_ERROR)
                        and cap is not None
                        and cap.fallback_strategy is not None
                        and self.hub.online
                        and not task.params.get("_no_fallback")
                    )
                    if not can_fallback:
                        raise
                    log.warning("backend fetch failed, falling back to extension", task_id=task.id, platform=task.platform, action=task.action, code=be.raw_code, fallback=cap.fallback_strategy)
                    raw = await self.hub.dispatch(
                        {
                            "id": task.id,
                            "platform": task.platform,
                            "action": task.action,
                            "params": task.params,
                            "strategy": cap.fallback_strategy,
                            "timeout_ms": task.timeout_ms,
                        },
                        timeout_s=task.timeout_ms / 1000,
                    )
            else:
                raw = await self.hub.dispatch(
                    {
                        "id": task.id,
                        "platform": task.platform,
                        "action": task.action,
                        "params": task.params,
                        "strategy": task.strategy,
                        "timeout_ms": task.timeout_ms,
                    },
                    timeout_s=task.timeout_ms / 1000,
                )
            try:
                if adapter and task.parse:
                    pw = getattr(adapter, "parse_with_params", None)
                    result = pw(task.action, raw, task.params) if pw else adapter.parse(task.action, raw)
                else:
                    result = raw
            except Exception as e:  # noqa: BLE001
                if self.traces is not None and not task._verification:
                    try:
                        self.traces.save(task.platform, task.action, "parse_error", task_id=task.id, error_code=ErrorCode.PARSE_ERROR.value, error_message=repr(e), raw=raw)
                    except Exception as te:  # noqa: BLE001
                        log.warning("trace write failed", task_id=task.id, error=repr(te))
                raise SocialLensError(ErrorCode.PARSE_ERROR, f"parse failed: {e!r}", {"raw": raw})
            self._finish(task, TaskStatus.DONE, result=result)
            if task.platform != "_system" and task.strategy != "backend":
                self._unreached.clear()  # a page answered: Chrome is fine
            log.info("task done", task_id=task.id, elapsed_ms=int((time.monotonic() - started) * 1000))
        except SocialLensError as e:
            if e.code == ErrorCode.TIMEOUT and task.platform != "_system" and task.strategy != "backend" and task.id not in self.hub.page_reached:
                self._unreached.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "task_id": task.id, "platform": task.platform, "action": task.action})
                del self._unreached[:-20]
                if len(self._unreached) >= STUCK_MIN_TIMEOUTS:
                    log.warning("page tasks time out without their tab answering; Chrome may be stuck", count=len(self._unreached), platforms=sorted({u["platform"] for u in self._unreached}))
            if e.code in (ErrorCode.RATE_LIMITED, ErrorCode.CAPTCHA_REQUIRED):
                self.record_risk(task, q, e)
                if self.pause_on_rate_limit_s > 0:
                    q.paused_until = time.monotonic() + self.pause_on_rate_limit_s
                    q.pause_reason = e.code
                log.warning("platform queue paused", platform=task.platform, reason=e.code, seconds=self.pause_on_rate_limit_s)
            self._finish(task, TaskStatus.FAILED, error=e.to_dict())
            log.warning("task failed", task_id=task.id, code=e.code.value, message=None if task._verification else e.message)
        finally:
            q.running = None

    def _finish(self, task: Task, status: TaskStatus, result: Any = None, error: dict | None = None) -> None:
        task.status = status
        task.result = result
        task.error = error
        task.touch()
        self.db.save_task(task)
        try:
            self.evidence.finish(task)
        except Exception:
            # Observability must not change the result of a completed platform task.
            log.exception("could not store action check", platform=task.platform, action=task.action)
        ev = self._done.get(task.id)
        if ev:
            ev.set()
        if task._verification:
            self._tasks.pop(task.id, None)
            self._done.pop(task.id, None)
