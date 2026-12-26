"""Reddit adapter. Public read actions use strategy='backend' (.json API via httpx) with
automatic fallback to the browser tab ('call') on 403/429/HTTP errors; get_feed stays on
the browser tab for the signed-in home feed. Notes: docs/platforms/reddit.md"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import httpx

from ...models.errors import ErrorCode, SocialLensError
from ..base import Capability, PlatformAdapter, RateLimit
from ..bilibili.cursor import decode_cursor
from . import parsers

SITE = "https://www.reddit.com"
_USER_AGENT = "SocialLens/0.1 (local personal research gateway)"


class RedditAdapter(PlatformAdapter):
    id = "reddit"
    name = "Reddit"
    home_url = f"{SITE}/"
    login_url = f"{SITE}/login/"
    login_hint = "打开 reddit.com 登录（不登录也能看公开内容，登录后才有个人首页流）"
    domains = ("www.reddit.com", "old.reddit.com", "reddit.com")
    risk_level = "medium"
    rate_limit = RateLimit(interval_s=2.0, jitter_s=1.0, page_loads=40)
    capabilities = {
        "echo": Capability("echo", "call", "Round-trip through a Reddit tab", 30000, internal=True),
        "search_posts": Capability("search_posts", "backend", "Search posts (order: relevance | hot | top | new | comments)", 30000, fallback_strategy="call"),
        "search_users": Capability("search_users", "backend", "Search users", 30000, fallback_strategy="call"),
        "get_post": Capability("get_post", "backend", "Post by id (t3 id, with or without the t3_ prefix)", 30000, fallback_strategy="call"),
        "get_comments": Capability("get_comments", "backend", "Top-level comments of a post (mode: confidence | top | new | controversial | old | qa)", 30000, fallback_strategy="call"),
        "get_replies": Capability("get_replies", "backend", "Replies under one comment", 30000, fallback_strategy="call"),
        "get_user": Capability("get_user", "backend", "User by name", 30000, fallback_strategy="call"),
        "get_user_posts": Capability("get_user_posts", "backend", "Posts submitted by a user (order: new | hot | top)", 30000, fallback_strategy="call"),
        "get_feed": Capability("get_feed", "call", "Home feed (/best, personalised when logged in)", 30000),
        "get_trending": Capability("get_trending", "backend", "r/popular", 30000, fallback_strategy="call"),
    }

    def build_params(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        p = dict(params)
        cursor = p.pop("cursor", None)
        if cursor:
            c = decode_cursor(cursor)  # listings: {"after": "t3_..."}; comments: {"children": [ids...]}
            if isinstance(c.get("children"), list):
                p["children"] = ",".join(c["children"][:100])
                p["_rest"] = c["children"][100:]
            else:
                p.update(c)
        return p

    @staticmethod
    def _backend_request(action: str, p: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        def _need(key: str) -> str:
            v = p.get(key)
            if not v:
                raise SocialLensError(ErrorCode.BAD_REQUEST, f"missing param: {key}")
            return str(v)

        if action == "search_posts":
            return "/search.json", {"q": _need("keyword"), "type": "link", "sort": p.get("order") or "relevance", "limit": 25, "after": p.get("after"), "include_over_18": "on"}
        if action == "search_users":
            return "/search.json", {"q": _need("keyword"), "type": "user", "limit": 25, "after": p.get("after")}
        if action == "get_post":
            return f"/comments/{_need('id').removeprefix('t3_')}.json", {"limit": 1}
        if action == "get_comments":
            post = _need("post_id").removeprefix("t3_")
            children = p.get("children")
            if children:
                return "/api/morechildren.json", {"api_type": "json", "link_id": f"t3_{post}", "children": children, "sort": p.get("mode") or "confidence", "limit_children": "false"}
            return f"/comments/{post}.json", {"sort": p.get("mode") or "confidence", "limit": 100, "depth": 1}
        if action == "get_replies":
            return f"/comments/{_need('post_id').removeprefix('t3_')}/_/{_need('comment_id').removeprefix('t1_')}.json", {"limit": 100, "depth": 2}
        if action == "get_user":
            return f"/user/{_need('id').removeprefix('u/')}/about.json", {}
        if action == "get_user_posts":
            return f"/user/{_need('id').removeprefix('u/')}/submitted.json", {"sort": p.get("order") or "new", "limit": 25, "after": p.get("after")}
        if action == "get_trending":
            return "/r/popular.json", {"limit": p.get("limit") or 25, "after": p.get("after"), "geo_filter": p.get("geo") or "GLOBAL"}
        raise SocialLensError(ErrorCode.UNSUPPORTED, f"reddit.{action} has no backend endpoint")

    async def fetch_backend(self, action: str, params: dict[str, Any], *, proxy: str | None = None) -> Any:
        path, query = self._backend_request(action, params)
        q: dict[str, Any] = {"raw_json": "1"}
        for k, v in query.items():
            if v is not None and v != "":
                q[k] = str(v)
        url = f"{SITE}{path}?{urlencode(q)}"
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0, proxy=proxy) as client:
                res = await client.get(url, headers={"accept": "application/json", "user-agent": _USER_AGENT})
        except httpx.TimeoutException as e:
            raise SocialLensError(ErrorCode.TIMEOUT, f"reddit backend request timed out: {e}") from e
        except httpx.HTTPError as e:
            raise SocialLensError(ErrorCode.EXTENSION_ERROR, f"reddit backend request failed: {e}") from e
        if res.status_code == 429:
            raise SocialLensError(ErrorCode.RATE_LIMITED, "reddit answered 429 (too many requests)")
        if res.status_code == 403:
            raise SocialLensError(ErrorCode.NOT_LOGGED_IN, "reddit answered 403 (private or login required)")
        if res.status_code == 404:
            raise SocialLensError(ErrorCode.NOT_FOUND, f"reddit answered 404 for {path}")
        if not res.is_success:
            raise SocialLensError(ErrorCode.EXTENSION_ERROR, f"reddit HTTP {res.status_code} for {path}")
        try:
            return res.json()
        except ValueError as e:
            raise SocialLensError(ErrorCode.PARSE_ERROR, f"reddit returned non-JSON for {path}: {e}") from e

    def parse(self, action: str, raw: Any) -> Any:
        fn = getattr(parsers, f"parse_{action}", None)
        return fn(raw) if fn else raw

    def parse_with_params(self, action: str, raw: Any, params: dict[str, Any]) -> Any:
        """morechildren pages need the ids not yet fetched (kept in the built params) for the next cursor."""
        if action == "get_comments" and isinstance(raw, dict) and isinstance(raw.get("json"), dict) and params.get("_rest") is not None:
            raw = {**raw, "_rest": params["_rest"]}
        return self.parse(action, raw)

    async def download_sources(self, post: dict[str, Any], run: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
        """v.redd.it video is DASH with separate audio (merged with ffmpeg); images and galleries are direct."""
        out: list[dict[str, Any]] = []
        for i, m in enumerate(post.get("media") or []):
            if not isinstance(m, dict) or not m.get("url"):
                continue
            extra = m.get("extra") or {}
            if m.get("type") == "video" and extra.get("audio_url"):
                base = str(extra["audio_url"]).rsplit("/", 1)[0]
                audio = [f"{base}/DASH_AUDIO_128.mp4", f"{base}/DASH_AUDIO_64.mp4", f"{base}/DASH_audio.mp4"]
                out.append({"index": i, "type": "video", "url": m["url"], "ext": "mp4", "parts": [{"url": m["url"], "ext": "mp4", "headers": {}}, {"url": audio[0], "backup_urls": audio[1:], "ext": "mp4", "headers": {}, "optional": True}]})
            else:
                out.append({"index": i, "type": m.get("type"), "url": m["url"], "headers": m.get("headers") or {}})
        return out
