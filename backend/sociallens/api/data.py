"""Platform-agnostic data routes. Each maps to a capability action; the adapter parses."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel
from fastapi import APIRouter, Query, Request

from ..collect import DEFAULT_MAX_PAGES, MAX_LIMIT, MAX_PAGES_CAP
from ..digest import DIGEST_WAIT_S, comment_digest as build_comment_digest, digest_url, mask_digest_authors
from ..models.errors import ErrorCode, SocialLensError
from .deps import ok, state
from .resolve import resolve_link

router = APIRouter(tags=["data"])


def _adapter(request: Request, platform: str):
    adapter = state(request).registry.get(platform)
    if adapter is None or platform.startswith("_"):
        raise SocialLensError(ErrorCode.UNKNOWN_PLATFORM, f"unknown platform: {platform}")
    return adapter


async def _run(request: Request, platform: str, action: str, params: dict[str, Any], kind: str | None = None, source: str = "api"):
    _adapter(request, platform)
    st = state(request)
    params = {k: v for k, v in params.items() if v is not None}
    instance = request.headers.get("x-sociallens-instance")
    if instance:
        params["_instance"] = instance  # pin to one extension instance (see hub.pick)
    if request.headers.get("x-sociallens-allow-anonymous") == "1":
        params["allow_anonymous"] = True  # dev/testing: skip the login gate
    task = await st.tasks.run(platform, action, params)
    result = task.result
    extra: dict[str, Any] = {"task_id": task.id}
    if isinstance(result, dict) and "items" in result:
        extra["cursor"] = result.get("cursor")
        if kind:
            st.db.upsert_items(kind, platform, result["items"])
            if result["items"]:
                extra["query_id"] = st.db.save_query(platform, action, params, kind, result["items"], source=source, task_id=task.id, first_page=not params.get("cursor"))
        data: Any = {"items": result["items"], "total": result.get("total")}
        if result.get("kind"):
            data["kind"] = result["kind"]  # "posts" | "topics" (trending lists)
    else:
        if kind and isinstance(result, dict) and result.get("id"):
            st.db.upsert_items(kind, platform, [result])
        data = result
    return ok(data, platform=platform, **extra)


@router.get("/{platform}/search")
async def search(
    request: Request,
    platform: str,
    keyword: str = Query(min_length=1),
    type: str = Query(default="post", pattern="^(post|user)$"),
    cursor: str | None = None,
    order: str | None = None,
):
    """Search a platform. type=post: posts / videos / notes; type=user: accounts. order is platform-specific. Paginate with cursor."""
    action = "search_posts" if type == "post" else "search_users"
    return await _run(request, platform, action, {"keyword": keyword, "cursor": cursor, "order": order}, kind="posts" if type == "post" else "users")


def _quota(request: Request, platform: str) -> dict[str, Any]:
    """Page-load budget of one platform queue (what risk control actually counts)."""
    st = state(request)
    rl = st.registry.get(platform).rate_limit
    q = st.tasks.status().get(platform) or {}
    return {
        "page_loads_used": q.get("page_loads_in_window", 0),
        "page_loads": rl.page_loads,
        "window_s": rl.window_s,
        "budget_wait_s": q.get("budget_wait_s", 0),
        "paused_for_s": q.get("paused_for_s", 0),
    }


@router.get("/search")
async def search_all(
    request: Request,
    keyword: str = Query(min_length=1),
    platforms: str = Query(min_length=1, description="comma-separated platform ids"),
    type: str = Query(default="post", pattern="^(post|user)$"),
):
    """Search several platforms at once with one keyword (platforms is comma-separated). Every platform runs in its own queue, in parallel, under its own rate limit and page-load budget, so this costs each platform exactly one page load, the same as searching it alone. One page per platform, no retries: a platform that fails or hits risk control is reported in its own entry and does not affect the others. Results stay grouped per platform (metrics are not comparable across sites); page on with /{platform}/search and that entry's cursor. quota shows each platform's page-load budget."""
    ids: list[str] = []
    for pid in (p.strip() for p in platforms.split(",")):
        if pid and pid not in ids:
            _adapter(request, pid)  # unknown names fail the whole call: a typo should be loud
            ids.append(pid)
    action = "search_posts" if type == "post" else "search_users"
    kind = "posts" if type == "post" else "users"

    async def one(pid: str) -> dict[str, Any]:
        entry: dict[str, Any] = {"platform": pid, "items": [], "total": None, "cursor": None, "task_id": None, "error": None}
        try:
            state(request).tasks.note_context(pid, "multi_search")
            r = await _run(request, pid, action, {"keyword": keyword}, kind=kind, source="multi_search")
            entry.update(items=r["data"]["items"], total=r["data"].get("total"), cursor=r.get("cursor"), task_id=r.get("task_id"))
        except SocialLensError as e:
            entry["error"] = e.to_dict()
        except Exception as e:  # noqa: BLE001 - one platform must never take the others down
            entry["error"] = {"code": ErrorCode.INTERNAL.value, "message": str(e)[:300]}
        entry["quota"] = _quota(request, pid)
        return entry

    results = await asyncio.gather(*(one(pid) for pid in ids))
    return ok({"keyword": keyword, "type": type, "results": list(results)})


# `xsec_token` is a 小红书 access token attached to every note/user reference (see
# docs/platforms/xiaohongshu.md); other platforms ignore it.


@router.get("/{platform}/posts/{post_id}")
async def get_post(request: Request, platform: str, post_id: str, xsec_token: str | None = None):
    """One post / video / note / article by its platform id (小红书 needs xsec_token from the item that referenced it)."""
    return await _run(request, platform, "get_post", {"id": post_id, "xsec_token": xsec_token}, kind="posts")


@router.get("/{platform}/posts/{post_id}/transcript")
async def get_transcript(request: Request, platform: str, post_id: str, lang: str | None = None, cid: str | None = None):
    """Video subtitles / transcript (YouTube uses backend direct fetch; Bilibili uses logged-in tab)."""
    return await _run(request, platform, "get_transcript", {"id": post_id, "lang": lang, "cid": cid}, kind=None)


@router.get("/{platform}/posts/{post_id}/comments")
async def get_comments(
    request: Request, platform: str, post_id: str, cursor: str | None = None, mode: int | None = None, xsec_token: str | None = None
):
    """Top-level comments of a post, paginated with cursor. mode: bilibili 3=hot 2=time."""
    return await _run(request, platform, "get_comments", {"post_id": post_id, "cursor": cursor, "mode": mode, "xsec_token": xsec_token}, kind="comments")


@router.get("/{platform}/posts/{post_id}/comments/{comment_id}/replies")
async def get_replies(request: Request, platform: str, post_id: str, comment_id: str, cursor: str | None = None, xsec_token: str | None = None):
    """Replies under one comment (楼中楼). Same {items, cursor, total} shape as comments; parent_id is the comment."""
    return await _run(request, platform, "get_replies", {"post_id": post_id, "comment_id": comment_id, "cursor": cursor, "xsec_token": xsec_token}, kind="comments")


@router.get("/{platform}/posts/{post_id}/comments/digest")
async def comment_digest(
    request: Request,
    platform: str,
    post_id: str,
    limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
    max_pages: int = Query(default=DEFAULT_MAX_PAGES, ge=1, le=MAX_PAGES_CAP),
    mode: int | None = None,
    xsec_token: str | None = None,
    include_post: bool = True,
    wait_s: float = DIGEST_WAIT_S,
    hide_authors: bool = False,
):
    """Collect up to `limit` records (including replies) or `max_pages` pages, whichever comes first.
    A login, CAPTCHA, rate limit or timeout error fetching details stops the request before
    comment collection. The compact digest includes the post, stats and text comments.
    top_comments ranks up to 20 entries with known likes. others lists remaining ranked
    entries followed by comments with unknown likes (null) in collection order.
    stats.without_likes counts missing values across all unique records, including replies
    and entries without text. The sum, max and median in stats.likes use known values
    only and are null when none are known. top20_share requires complete, nonnegative
    counts and a positive sum across all records.
    hide_authors=true clears display names. URLs and free text are unchanged.
    Each entry has a digest-local ref, text, likes, time and display name. When available,
    author_ref groups entries by account within this digest and parent_ref links to a
    visible parent or thread root.
    stats.top_level_with_text excludes replies and empty rows. For these comments,
    top_level_accounts counts distinct known accounts and top_level_without_author_ref
    counts comments with unknown accounts. stats.reported_total prefers the post count
    and falls back to collect.total, with reported_total_source. With include_post=false
    or missing post details, resolved preserves the requested platform and post ID.
    collect.pagination_exhausted only means no next page was supplied. Check count_comparison
    against the reported totals. Neither field proves that every reply was visible.
    When present, stats.comment_time_offset is the shared UTC offset of the minute-level
    comment times. The post's publish_time has its own offset."""
    return await load_comment_digest(request, platform, post_id, limit, max_pages, mode, xsec_token, include_post, wait_s, hide_authors)


@router.get("/comments/digest")
async def comment_digest_by_link(
    request: Request,
    url: str = Query(min_length=1, max_length=2000),
    limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
    max_pages: int = Query(default=DEFAULT_MAX_PAGES, ge=1, le=MAX_PAGES_CAP),
    mode: int | None = None,
    include_post: bool = True,
    wait_s: float = DIGEST_WAIT_S,
    hide_authors: bool = False,
):
    """The same digest for a pasted post link: full links, the apps' share short links (b23.tv,
    xhslink.com, v.douyin.com ...) or a bare BV id. Platform, post id and 小红书's xsec_token are
    taken from the link. Xiaohongshu URLs in the digest omit queries and fragments."""
    r = await resolve_link(url, state(request).downloads.proxy)
    if r["kind"] == "short_link":
        raise SocialLensError(ErrorCode.BAD_REQUEST, f"could not follow the {r['platform']} short link; open it and pass the full link")
    if r["kind"] != "post" or not r["platform"] or not r["id"]:
        source = {key: r[key] for key in ("platform", "kind", "id")}
        raise SocialLensError(ErrorCode.BAD_REQUEST, "not a post link", {"resolved": source})
    out = await load_comment_digest(request, r["platform"], r["id"], limit, max_pages, mode, r.get("xsec_token"), include_post, wait_s, hide_authors)
    resolved = {"platform": r["platform"], "id": r["id"]}
    for key in ("url", "short_link"):
        if r.get(key):
            resolved[key] = digest_url(r["platform"], r[key])
    out["data"]["resolved"] = resolved
    return out


async def load_comment_digest(
    request: Request, platform: str, post_id: str, limit: int, max_pages: int, mode: int | None,
    xsec_token: str | None, include_post: bool, wait_s: float, hide_authors: bool, *, search_post: dict | None = None,
) -> dict[str, Any]:
    _adapter(request, platform)
    st = state(request)
    # Topic research already has a post from search. Avoid another platform request.
    post, post_error = search_post, None
    if include_post and post is None:
        try:
            post = (await _run(request, platform, "get_post", {"id": post_id, "xsec_token": xsec_token}, kind="posts"))["data"]
        except SocialLensError as e:
            # Do not enqueue more work behind a platform pause or a blocked detail request.
            if e.code in (ErrorCode.CAPTCHA_REQUIRED, ErrorCode.RATE_LIMITED, ErrorCode.NOT_LOGGED_IN, ErrorCode.TIMEOUT):
                raise
            post_error = e.to_dict()  # unavailable details can still leave readable comments
    params: dict[str, Any] = {k: v for k, v in {"post_id": post_id, "mode": mode, "xsec_token": xsec_token}.items() if v is not None}
    if request.headers.get("x-sociallens-allow-anonymous") == "1":
        params["allow_anonymous"] = True
    post_total = ((post or {}).get("metrics") or {}).get("comments")
    task = await st.collects.start(platform, "get_comments", params, limit, max_pages, post_total=post_total)
    await st.collects.wait(task, wait_s)
    r = task.result or {}
    items = r.get("items") or []
    if not items and r.get("error"):
        err = r["error"]
        raise SocialLensError(err.get("code", ErrorCode.INTERNAL), err.get("message", ""), err.get("details"))
    out = build_comment_digest(items, post, list_total=r.get("total"))
    if hide_authors:
        mask_digest_authors(out)
    # Saved digests still need a source when the caller already has the post or
    # its detail request failed. The link route adds a reference URL separately.
    if not (out["post"] or {}).get("id"):
        out["resolved"] = {"platform": platform, "id": post_id}
    out["collect"] = {
        "task_id": task.id, "status": task.status,
        **{key: r.get(key) for key in (
            "limit", "max_pages", "pages", "total", "post_total", "pagination_exhausted",
            "count_comparison", "complete", "stopped_by", "error",
        )},
    }
    if post_error:
        out["post_error"] = post_error
    return ok(out, platform=platform, task_id=task.id)


@router.get("/{platform}/users/{user_id}")
async def get_user(request: Request, platform: str, user_id: str, xsec_token: str | None = None):
    """Profile of a user / channel by id or handle (youtube @handle, x screen name)."""
    return await _run(request, platform, "get_user", {"id": user_id, "xsec_token": xsec_token}, kind="users")


@router.get("/{platform}/users/{user_id}/posts")
async def get_user_posts(
    request: Request, platform: str, user_id: str, cursor: str | None = None, order: str | None = None, xsec_token: str | None = None
):
    """Posts of a user, newest first, paginated with cursor."""
    return await _run(request, platform, "get_user_posts", {"id": user_id, "cursor": cursor, "order": order, "xsec_token": xsec_token}, kind="posts")


@router.get("/{platform}/trending")
async def get_trending(request: Request, platform: str):
    """Trending list: hot posts (bilibili, youtube; data.kind=posts) or hot topics (douyin, x, xiaohongshu; data.kind=topics)."""
    return await _run(request, platform, "get_trending", {}, kind=None)


@router.get("/{platform}/feed")
async def get_feed(request: Request, platform: str, cursor: str | None = None):
    """The logged-in account's home / recommendation feed, paginated with cursor."""
    return await _run(request, platform, "get_feed", {"cursor": cursor}, kind="posts")


class ActionBody(BaseModel):
    params: dict[str, Any] = {}


@router.post("/{platform}/actions/{action}")
async def run_action(request: Request, platform: str, action: str, body: ActionBody | None = None):
    """Run any action a platform declares (see /{platform}/capabilities: its params and description),
    including platform-specific ones that have no route of their own. Lists come back as
    {items, cursor, total} like the other routes; pass cursor in params for the next page.
    Internal plumbing actions are refused."""
    adapter = _adapter(request, platform)
    cap = adapter.capability(action)
    if cap is None or cap.internal:
        actions = [c.action for c in adapter.capabilities.values() if not c.internal]
        raise SocialLensError(ErrorCode.UNSUPPORTED, f"{platform} has no action {action}", {"actions": actions})
    # "_..." keys steer routing inside the backend (_instance, _strategy) and allow_anonymous is a
    # dev header; neither may come in through params.
    params = {k: v for k, v in (body.params if body else {}).items() if not k.startswith("_") and k != "allow_anonymous"}
    return await _run(request, platform, action, params, kind=cap.item_kind)


# ---- downloads ---------------------------------------------------------------------


class DownloadBody(BaseModel):
    media_index: int | None = None  # only this MediaItem (index in post.media); default: all
    xsec_token: str | None = None
    mode: str | None = None  # bilibili: dash | mp4
    wait: bool = False  # block until finished (up to wait_s) instead of returning at once
    wait_s: float = 600


@router.post("/{platform}/posts/{post_id}/download")
async def download_post(request: Request, platform: str, post_id: str, body: DownloadBody | None = None):
    """Download a post's media into data/downloads/{platform}/{author}/. Returns the task; poll GET /tasks/{id}."""
    _adapter(request, platform)
    st = state(request)
    body = body or DownloadBody()
    params = {k: v for k, v in {"media_index": body.media_index, "xsec_token": body.xsec_token, "mode": body.mode}.items() if v is not None}
    if request.headers.get("x-sociallens-allow-anonymous") == "1":
        params["allow_anonymous"] = True
    task = await st.downloads.start(platform, post_id, params)
    if body.wait:
        await st.downloads.wait(task, body.wait_s)
    return ok(task.public(), platform=platform, task_id=task.id)


@router.get("/downloads")
async def list_downloads(request: Request, platform: str | None = None, limit: int = 50):
    """Recent download tasks with per-file progress, paths and errors."""
    st = state(request)
    return ok([t.public() for t in st.downloads.list(platform, limit)])


# ---- multi-page collection ------------------------------------------------------------------


class CollectBody(BaseModel):
    action: str  # search_posts | search_users | get_comments | get_replies | get_user_posts | get_feed | get_trending
    params: dict[str, Any] = {}
    limit: int | None = None  # max items (default 100, cap 1000)
    max_pages: int | None = None  # default 20, cap 100
    stop_at_cached: bool = False  # incremental: skip cached items and stop early on cached streak
    since_time: str | None = None  # incremental: skip items older than ISO time/date and stop early
    wait: bool = False
    wait_s: float = 900


@router.post("/{platform}/collect")
async def collect(request: Request, platform: str, body: CollectBody):
    """Page through a list in the background. Poll GET /tasks/{id}.

    pagination_exhausted means the last page had no cursor. An empty page with a cursor stops
    as empty_page. count_comparison is unknown, below_reported, matches_reported, above_reported
    or conflicting_totals. complete requires exhausted pagination, matching counts and no skipped
    items. Even a match is not proof of access to all records on the site.
    """
    _adapter(request, platform)
    st = state(request)
    params = dict(body.params)
    if request.headers.get("x-sociallens-allow-anonymous") == "1":
        params["allow_anonymous"] = True
    task = await st.collects.start(
        platform,
        body.action,
        params,
        body.limit,
        body.max_pages,
        stop_at_cached=body.stop_at_cached,
        since_time=body.since_time,
    )
    if body.wait:
        await st.collects.wait(task, body.wait_s)
    return ok(task.public(), platform=platform, task_id=task.id)


@router.get("/collects")
async def list_collects(request: Request, platform: str | None = None, limit: int = 50, full: bool = False):
    """Recent multi-page collect tasks with count, pages and stop reason. The collected items are
    left out (result.item_count) unless full=true; GET /tasks/{id} returns one collect with them."""
    st = state(request)
    return ok([t.public() for t in st.collects.list(platform, limit, trim=not full)])

