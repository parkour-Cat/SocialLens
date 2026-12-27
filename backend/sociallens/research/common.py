"""Allowlisted fields for portable, user-selected research records."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from ..models.errors import ErrorCode, SocialLensError


def bad(message: str) -> SocialLensError:
    return SocialLensError(ErrorCode.BAD_REQUEST, message)


def clean_url(value: object) -> str | None:
    """Drop tracking, access tokens, credentials and fragments. Keep public video IDs."""
    if not isinstance(value, str) or len(value) > 4096 or re.search(r"[\x00-\x1f\\]", value):
        return None
    try:
        u = urlsplit(value.strip())
        if u.scheme not in {"http", "https"} or not u.hostname or u.username or u.password:
            return None
        query = ""
        if (u.hostname == "youtube.com" or u.hostname.endswith(".youtube.com")) and u.path == "/watch":
            video = parse_qs(u.query).get("v", [""])[0]
            if re.fullmatch(r"[-\w]{1,64}", video):
                query = urlencode({"v": video})
        return urlunsplit((u.scheme, u.netloc, u.path, query, ""))
    except ValueError:
        return None


def text(value: object, length: int) -> str:
    return value.strip()[:length] if isinstance(value, str) else ""


def counter(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def error_code(value: object) -> str | None:
    if not value:
        return None
    code = value.get("code") if isinstance(value, dict) else value
    return code if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,48}", code) else "unknown"


def post_info(post: dict) -> dict:
    """Never pass through a platform's raw payload, account object or headers."""
    metrics = post.get("metrics") if isinstance(post.get("metrics"), dict) else {}
    return {
        "id": text(str(post.get("id") or ""), 256),
        "title": text(post.get("title") or post.get("content"), 220),
        "url": clean_url(post.get("url")),
        "publish_time": text(post.get("publish_time"), 48) or None,
        "metrics": {k: metrics[k] for k in ("likes", "comments", "views", "shares", "collects") if type(metrics.get(k)) is int},
    }
