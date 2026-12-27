"""Bounded, user-initiated reads. No scheduled comment collection or persisted inputs."""

from __future__ import annotations

from collections import Counter

from ..models.errors import ErrorCode, SocialLensError
from ..models.task import TaskStatus
from ..tasks.evidence import BLOCKED, Read
from ..tasks.manager import TaskManager


class ActionVerifier:
    def __init__(self, tasks: TaskManager):
        self.tasks = tasks
        self.active: set[str] = set()

    async def verify(self, target: dict, keyword: str, check_next: bool) -> dict:
        platform = target["platform"]
        adapter = self.tasks.registry.get(platform)
        if not adapter or target["kind"] != "post" or not target.get("id"):
            raise SocialLensError(ErrorCode.BAD_REQUEST, "Use a supported post link or BV id.")
        if not adapter.capability("get_post"):
            raise SocialLensError(ErrorCode.UNSUPPORTED, "This platform has no post reader.")
        if platform in self.active:
            raise SocialLensError(ErrorCode.BAD_REQUEST, "Verification is already running for this platform.")
        self.active.add(platform)
        try:
            return await self._run(platform, target, keyword, check_next)
        finally:
            self.active.discard(platform)

    async def _run(self, platform: str, target: dict, keyword: str, check_next: bool) -> dict:
        token = {"xsec_token": target["xsec_token"]} if target.get("xsec_token") else {}
        comments = {"post_id": target["id"], **token}
        plan = []
        if keyword:
            plan.append(("search_posts", "first", {"keyword": keyword}))
        plan.append(("get_post", "single", {"id": target["id"], **token}))
        plan.append(("get_comments", "first", comments))
        if check_next:
            plan.append(("get_comments", "next", comments))

        adapter = self.tasks.registry.get(platform)
        hub = self.tasks.hub
        evidence = self.tasks.evidence
        stop = cursor = None
        checks = []
        for action, stage, params in plan:
            cap = adapter.capability(action)
            if not cap or cap.internal:
                checks.append({"platform": platform, "action": action, "stage": stage,
                               "state": "skipped", "code": "unsupported"})
                continue
            if stop or (stage == "next" and not cursor):
                checks.append(evidence.save(Read(platform, action, stage, 0), "skipped", stop or "no_next_page"))
                continue
            if stage == "next":
                params = {**params, "cursor": cursor}
            read = evidence.begin(platform, action, params, True)
            try:
                if cap.strategy != "backend":
                    if not hub.online:
                        raise SocialLensError(ErrorCode.EXTENSION_OFFLINE)
                    tab = hub.tab_states.get(platform, {})
                    if tab.get("logged_in") is False and tab.get("login_required") is not False:
                        raise SocialLensError(ErrorCode.NOT_LOGGED_IN)
                self.tasks.note_context(platform, "verification")
                task = await self.tasks.run(platform, action, params, timeout_s=90.0, verification=True)
                if task.status == TaskStatus.CANCELLED:
                    raise SocialLensError(ErrorCode.TIMEOUT)
                row = evidence.measure(read, task.result)
                if action == "get_comments" and stage == "first" and row["state"] == "ok":
                    cursor = task.result.get("cursor")
            except SocialLensError as exc:
                row = evidence.failure(read, exc.code.value)
            checks.append(row)
            if row["code"] in BLOCKED | {"timeout", "internal", "extension_error"} or (
                action == "get_comments" and row["state"] != "ok"
            ):
                stop = row["code"]
        return {"platform": platform, "checks": checks,
                "summary": dict(Counter(i["state"] for i in checks), total=len(checks))}
