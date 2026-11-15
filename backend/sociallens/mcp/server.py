"""MCP server: a thin stdio shell over the local REST API.

No business logic lives here. Every tool is one HTTP call to the backend (default
http://127.0.0.1:17800, override with SOCIALLENS_URL); the backend does routing, parsing and
caching. Run with `uv run sociallens-mcp` or `python -m sociallens.mcp`.

Uses the official MCP Python SDK 2.x (`mcp.server.mcpserver.MCPServer`).
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError

DEFAULT_URL = "http://127.0.0.1:17800"
TIMEOUT_S = 240.0  # page-level tasks can take a while (navigate + scroll); the backend has its own per-task timeout

INSTRUCTIONS = """SocialLens exposes the user's own logged-in social media accounts (running in their Chrome
extension) as data tools. Call `list_platforms` first: it gives every platform id, which are logged in, and which
actions each supports. If a platform is not logged in, tell the user the login_url / login_hint from that
result and stop. Never try to work around captchas, risk control or login walls: a `captcha_required`
error means the user must handle it in the browser, then call `resume`.

Lists return {items, cursor, total}: pass `cursor` back to get the next page. Cursors are short-lived
(they pin a browser tab); a `cursor_expired` error means start again from page 1. 小红书 ids need the
`xsec_token` that came with the item that referenced them. Each call drives a real browser tab, so
requests are rate limited per platform; expect a few seconds each.

The common actions (search, get_post, get_comments, get_user ...) have their own tools and work the same
on every platform. A platform's `extra_actions` in list_platforms are specific to it: read their params
with `get_capabilities`, then call them with `run_action`.

Users usually paste links, often the apps' share short links: `resolve` turns any link into platform + id
(+ xsec_token), and `comment_digest` takes the link directly."""


class Backend:
    """HTTP client for the REST API; one instance per server."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    async def call(self, method: str, path: str, params: dict[str, Any] | None = None, body: dict | None = None) -> dict[str, Any]:
        query = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=TIMEOUT_S) as client:
                res = await client.request(method, path, params=query, json=body)
        except httpx.ConnectError as e:
            raise ToolError(f"SocialLens backend is not running at {self.base_url} (start it with `uv run sociallens`): {e}") from e
        except httpx.TimeoutException as e:
            raise ToolError(f"backend did not answer within {TIMEOUT_S:.0f}s: {e}") from e
        try:
            payload = res.json()
        except ValueError as e:
            raise ToolError(f"backend returned non-JSON (HTTP {res.status_code}): {res.text[:200]}") from e
        if not isinstance(payload, dict) or not payload.get("success"):
            err = (payload or {}).get("error") if isinstance(payload, dict) else None
            if isinstance(err, dict):
                msg = f"{err.get('code')}: {err.get('message')}"
                details = err.get("details")
                if details:
                    msg += f" {json.dumps(details, ensure_ascii=False)[:500]}"
                raise ToolError(msg)
            raise ToolError(f"backend error HTTP {res.status_code}: {res.text[:300]}")
        payload.pop("success", None)
        return payload


def _compact_platform(p: dict[str, Any], logged_in: bool | None) -> dict[str, Any]:
    caps = [c for c in p.get("capabilities") or [] if isinstance(c, dict) and not c.get("internal")]
    return {
        "id": p.get("id"),
        "name": p.get("name"),
        "logged_in": logged_in,
        "login_url": p.get("login_url"),
        "login_hint": p.get("login_hint"),
        "risk_level": p.get("risk_level"),
        "actions": [c["action"] for c in caps if c.get("standard")],
        "extra_actions": [c["action"] for c in caps if not c.get("standard")],
    }


def build_server(base_url: str | None = None) -> MCPServer:
    backend = Backend(base_url or os.environ.get("SOCIALLENS_URL") or DEFAULT_URL)
    server = MCPServer("sociallens", instructions=INSTRUCTIONS, version="0.1.0")

    # ---- system --------------------------------------------------------------------

    @server.tool(description="Backend health, extension connection, and per-platform login state / open tabs.")
    async def status() -> dict[str, Any]:
        return await backend.call("GET", "/api/v1/status")

    @server.tool(description="All platforms, one compact entry each: id, name, logged_in, login_url, login_hint, risk_level, actions (common actions, each with its own tool) and extra_actions (specific to this platform: see get_capabilities, call with run_action). Call this first.")
    async def list_platforms() -> dict[str, Any]:
        platforms = await backend.call("GET", "/api/v1/platforms")
        state = await backend.call("GET", "/api/v1/status")
        logged = (state.get("data") or {}).get("platforms") or {}
        items = platforms.get("data") or []
        # Compact on purpose: this list grows with every platform and lands in the model's context
        # on every session. Rate limits, domains and per-action detail are in get_capabilities.
        platforms["data"] = [_compact_platform(p, (logged.get(p.get("id")) or {}).get("logged_in")) for p in items if isinstance(p, dict)]
        return platforms

    @server.tool(description="One platform in full: every action with its description, params (for extra_actions), strategy (call = request in an open tab, navigate = opens a page, slower and counts against the page-load budget) and timeout, plus the rate limit.")
    async def get_capabilities(platform: str) -> dict[str, Any]:
        out = await backend.call("GET", f"/api/v1/{platform}/capabilities")
        data = out.get("data")
        if isinstance(data, dict):
            data["capabilities"] = [c for c in data.get("capabilities") or [] if not c.get("internal")]
        return out

    @server.tool(description="Resume a platform queue that paused itself after captcha_required / rate_limited, once the user has dealt with it in the browser.")
    async def resume(platform: str) -> dict[str, Any]:
        return await backend.call("POST", f"/api/v1/{platform}/resume")

    @server.tool(description="Past list queries made through this tool (search, comments, user posts, feed, trending, collect), newest first: when, platform, action, key, item count, source. Filter by platform / action / a substring of the key. Use get_query for the items of one.")
    async def query_history(platform: str | None = None, action: str | None = None, q: str | None = None, limit: int = 50) -> dict[str, Any]:
        return await backend.call("GET", "/api/v1/queries", {"platform": platform, "action": action, "q": q, "limit": limit})

    @server.tool(description="The items a past query returned (as cached now), each with metrics_then: the metric snapshot at the time of that query.")
    async def get_query(query_id: int) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/queries/{query_id}")

    @server.tool(description="Metric snapshots of one cached post or user over time (likes, comments, views, followers...), oldest first; one snapshot per observed change. kind is posts or users.")
    async def item_history(kind: str, platform: str, item_id: str) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/items/{kind}/{platform}/{item_id}/history")

    @server.tool(description="Known issues: what does not work and why (open bugs, unverified code, site limits, deliberate choices), per platform. Read it before investigating a failing platform.")
    async def known_issues(platform: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", "/api/v1/known-issues", {"platform": platform})

    @server.tool(description="Platform health: the latest probe per platform (ok / broken / blocked / skipped, with broken_since and last_ok_at). check=true runs the probes now (one cheap page load per platform) and waits for them; use it when a platform keeps failing to tell a site change (broken) from a login or captcha problem (blocked).")
    async def health(check: bool = False) -> dict[str, Any]:
        if check:
            await backend.call("POST", "/api/v1/health/check", body={"wait": True})
        out = await backend.call("GET", "/api/v1/health/platforms")
        out["risk"] = (await backend.call("GET", "/api/v1/risk/events", {"limit": 20})).get("data")
        return out

    @server.tool(description="Look up a task by id (state, result, error) for long-running calls that returned a task_id.")
    async def get_task(task_id: str) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/tasks/{task_id}")

    # ---- data ----------------------------------------------------------------------

    @server.tool(description="Search one platform, or several at once by passing comma-separated platform ids (e.g. 'tiktok,x,xiaohongshu,youtube'): they run in parallel, each under its own rate limit, and the result is {keyword, type, results: [{platform, items, cursor, total, error, quota}]} with one entry per platform, so one platform's failure or captcha does not affect the others. type=post searches posts/videos/notes, type=user searches accounts. A single platform returns {items, cursor, total}; pass cursor back to that platform for the next page (cursor/order apply to single-platform calls only).")
    async def search(platform: str, keyword: str, type: str = "post", cursor: str | None = None, order: str | None = None) -> dict[str, Any]:
        if type not in ("post", "user"):
            raise ToolError("type must be 'post' or 'user'")
        if "," in platform:
            if cursor or order:
                raise ToolError("cursor and order only apply to a single platform; page on with that platform's own search")
            return await backend.call("GET", "/api/v1/search", {"keyword": keyword, "platforms": platform, "type": type})
        return await backend.call("GET", f"/api/v1/{platform}/search", {"keyword": keyword, "type": type, "cursor": cursor, "order": order})

    @server.tool(description="One post / video / note / article by its platform id (小红书 needs xsec_token from the referencing item). Includes media urls and metrics.")
    async def get_post(platform: str, post_id: str, xsec_token: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/posts/{post_id}", {"xsec_token": xsec_token})

    @server.tool(description="Comments of a post, paginated with cursor. `mode` is a platform-specific sort (bilibili: 2=time 3=hot).")
    async def get_comments(platform: str, post_id: str, cursor: str | None = None, mode: int | None = None, xsec_token: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/posts/{post_id}/comments", {"cursor": cursor, "mode": mode, "xsec_token": xsec_token})

    @server.tool(description="Replies under one comment (楼中楼), paginated with cursor. comment_id comes from get_comments items; their raw.reply_count / sub_comment_count tells whether there are any.")
    async def get_replies(platform: str, post_id: str, comment_id: str, cursor: str | None = None, xsec_token: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/posts/{post_id}/comments/{comment_id}/replies", {"cursor": cursor, "xsec_token": xsec_token})

    @server.tool(description="Up to `limit` comments of a post (default 200, max 1000; pages for you) as a compact digest for analysis: post {title, author, metrics}, stats {fetched, top_level, replies, reported_total, first/last time, likes sum/median/max and the share the top 20 hold, busiest_days, repeat_authors}, top_comments (20 most liked) and others, each {likes, time, author, text, replies}. Text only, no raw payload. Use this rather than get_comments when the question is what the audience thinks; collect.stopped_by says whether the list ended or the limit was hit. Pass `url` with whatever link the user gave (full link, an app's share short link such as b23.tv / xhslink.com / v.douyin.com, or a bare BV id): platform, post id and 小红书's xsec_token are taken from it. Or pass platform + post_id (+ xsec_token for 小红书).")
    async def comment_digest(url: str | None = None, platform: str | None = None, post_id: str | None = None, limit: int = 200, mode: int | None = None, xsec_token: str | None = None) -> dict[str, Any]:
        if url:
            return await backend.call("GET", "/api/v1/comments/digest", {"url": url, "limit": limit, "mode": mode})
        if not (platform and post_id):
            raise ToolError("pass url (a link to the post), or platform and post_id")
        return await backend.call("GET", f"/api/v1/{platform}/posts/{post_id}/comments/digest", {"limit": limit, "mode": mode, "xsec_token": xsec_token})

    @server.tool(description="What a pasted link or id points at: platform, kind (post | user | keyword | short_link), id, and 小红书's xsec_token. Share short links (b23.tv, xhslink.com, v.douyin.com, v.kuaishou.com, youtu.be, redd.it, vm.tiktok.com ...) are followed to the full link. Use it to turn a link the user gives into the platform + id other tools take.")
    async def resolve(link: str) -> dict[str, Any]:
        return await backend.call("GET", "/api/v1/resolve", {"q": link})

    @server.prompt(
        name="analyze_comments",
        title="Analyze a post's comments",
        description="Summarise what the audience of one post thinks: sentiment, themes with quotes, questions, disagreements. Arguments: link (the post's link, a share short link, or a BV id), optional limit.",
    )
    def analyze_comments(link: str, limit: str = "200") -> str:
        return f"""Call comment_digest(url={json.dumps(link.strip(), ensure_ascii=False)}, limit={int(limit) if str(limit).strip().isdigit() else 200}), then write an analysis of the comments for the user, in the user's language.

Cover, in this order:
1. What the post is (title, author, its metrics) and the sample: how many comments you read out of reported_total, the period they span, and whether collect stopped at the limit or the end of the list.
2. Overall reception: the balance of positive, negative and neutral comments, as an estimate, with how sure you are.
3. The 3 to 6 main themes. For each: what people say, roughly how common it is, and one or two short verbatim quotes with their like counts.
4. Questions and requests the audience addresses to the author.
5. Disagreements or controversies, with both sides.
6. Anything notable in the stats: a few comments holding most of the likes (top20_share), bursts on certain days, authors who comment many times.

Rules: quote comments verbatim and mark quotes as quotes; never invent comments or numbers; likes say what resonated, not how many people agree; say when the sample is too small to conclude something. Do not reproduce commenters' names unless the user asks."""

    @server.tool(description="Profile of a user / channel / account by platform id or handle (youtube accepts @handle, x accepts screen name).")
    async def get_user(platform: str, user_id: str, xsec_token: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/users/{user_id}", {"xsec_token": xsec_token})

    @server.tool(description="Posts of a user / channel, newest first, paginated with cursor.")
    async def get_user_posts(platform: str, user_id: str, cursor: str | None = None, order: str | None = None, xsec_token: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/users/{user_id}/posts", {"cursor": cursor, "order": order, "xsec_token": xsec_token})

    @server.tool(description="The logged-in account's home / recommendation feed, paginated with cursor.")
    async def get_feed(platform: str, cursor: str | None = None) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/feed", {"cursor": cursor})

    @server.tool(description="Trending list of a platform: hot videos (bilibili, youtube: items are posts) or hot search topics (douyin, x, xiaohongshu: items have rank/title/heat/url).")
    async def get_trending(platform: str) -> dict[str, Any]:
        return await backend.call("GET", f"/api/v1/{platform}/trending")

    @server.tool(description="Collect many pages of a list action in one call: action is one of search_posts / search_users / get_comments / get_replies / get_user_posts / get_feed / get_trending, params are that action's params (keyword, post_id, user_id, comment_id, xsec_token...). Pages until `limit` items (default 100, max 1000), the end of the list, or max_pages. Result: items, count, pages, complete, stopped_by (limit|no_more|max_pages|error), error. Prefer this over looping cursors yourself.")
    async def collect(platform: str, action: str, params: dict[str, Any] | None = None, limit: int = 100, max_pages: int = 20, wait: bool = True, wait_s: float = 900) -> dict[str, Any]:
        return await backend.call("POST", f"/api/v1/{platform}/collect", body={"action": action, "params": params or {}, "limit": limit, "max_pages": max_pages, "wait": wait, "wait_s": wait_s})

    @server.tool(description="Run an action specific to one platform: one of the extra_actions list_platforms shows for it (get_capabilities gives its params). params is that action's params; for lists pass cursor in params to get the next page. The common actions have their own tools; use those instead.")
    async def run_action(platform: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return await backend.call("POST", f"/api/v1/{platform}/actions/{action}", body={"params": params or {}})

    # ---- downloads -----------------------------------------------------------------

    @server.tool(description="Download a post's media (video / images) to the local disk under data/downloads/{platform}/{author}/. Returns the task with file paths; with wait=false poll get_task. media_index picks one MediaItem of the post; mode=mp4 forces single-file B 站 download.")
    async def download(platform: str, post_id: str, media_index: int | None = None, xsec_token: str | None = None, mode: str | None = None, wait: bool = True, wait_s: float = 600) -> dict[str, Any]:
        body = {k: v for k, v in {"media_index": media_index, "xsec_token": xsec_token, "mode": mode, "wait": wait, "wait_s": wait_s}.items() if v is not None}
        return await backend.call("POST", f"/api/v1/{platform}/posts/{post_id}/download", body=body)

    @server.tool(description="Recent download tasks (paths, progress, errors).")
    async def list_downloads(platform: str | None = None, limit: int = 20) -> dict[str, Any]:
        return await backend.call("GET", "/api/v1/downloads", {"platform": platform, "limit": limit})

    # ---- resources -----------------------------------------------------------------

    @server.resource("sociallens://platforms", description="Platform list with login guidance, as JSON.", mime_type="application/json")
    async def platforms_resource() -> str:
        try:
            return json.dumps(await backend.call("GET", "/api/v1/platforms"), ensure_ascii=False, indent=2)
        except ToolError as e:
            raise ResourceError(str(e)) from e

    @server.resource("sociallens://raw/{platform}/{date}", description="Raw captured responses saved for a platform on a date (YYYY-MM-DD or 'today'), for inspecting what the site returns.", mime_type="application/json")
    async def raw_resource(platform: str, date: str) -> str:
        try:
            return json.dumps(await backend.call("GET", f"/api/v1/{platform}/raw", {"date": None if date == "today" else date}), ensure_ascii=False, indent=2)
        except ToolError as e:
            raise ResourceError(str(e)) from e

    return server


def main() -> None:
    import logging

    logging.getLogger("httpx").setLevel(logging.WARNING)  # stderr noise for the MCP host
    build_server().run("stdio")


if __name__ == "__main__":
    main()
