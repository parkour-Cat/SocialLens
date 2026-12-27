"""Comment digest: many comments of one post, compacted for a reader with a small budget (an LLM
over MCP, or a person skimming).

The raw comment lists are mostly platform payload (`raw`, avatars, badges); a model analysing
what an audience thinks needs the text, the likes, when, and who. The digest keeps exactly that,
puts the most-liked comments first and adds the numbers a summary should quote (how many,
over what period, how concentrated the likes are, who keeps commenting).
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime
from typing import Any

DIGEST_WAIT_S = 600
TEXT_MAX = 300
TOP_N = 20
TOP_AUTHORS = 10


def _text(s: Any, limit: int = TEXT_MAX) -> str:
    t = " ".join(str(s or "").split())  # newlines / runs of spaces -> one space
    return t if len(t) <= limit else t[: limit - 1] + "…"


def _reply_count(c: dict) -> int | None:
    raw = c.get("raw") if isinstance(c.get("raw"), dict) else {}
    for k in ("rcount", "reply_count", "sub_comment_count", "replies", "reply_total"):
        v = raw.get(k)
        if isinstance(v, int):
            return v
    return None


def _relative(c: dict) -> str | None:
    """The site's own relative time ("1 year ago", "3天前") when that is all it gave (YouTube):
    publish_time is then only an estimate derived from it."""
    raw = c.get("raw") if isinstance(c.get("raw"), dict) else {}
    v = raw.get("published_text")
    return v if isinstance(v, str) and v else None


def _comment_time_offset(comments: list[dict]) -> str | None:
    """Keep a shared UTC offset once, without changing the compact minute on each line."""
    shared = None
    for c in comments:
        stamp = c.get("publish_time")
        if not stamp:
            continue
        try:
            offset = datetime.fromisoformat(stamp).strftime("%:z")
        except ValueError:
            return None
        if not offset or (shared is not None and shared != offset):
            return None
        shared = offset
    return shared


def _account_key(c: dict) -> tuple[str, str] | None:
    """Use the platform's account identifier when available, never a display-name fallback."""
    author = c.get("author") or {}
    uid = str(author.get("id") or "").strip()
    if not uid.strip("0") or uid.lower() in {"none", "null", "-1", "[deleted]", "[removed]"}:
        return None
    platform = author.get("platform") or c.get("platform") or ""
    # YouTube's parser substitutes the display name when the channel is missing.
    # On e.g. Reddit the username itself is a valid account identifier.
    if platform == "youtube" and not author.get("url") and uid == (author.get("name") or "").strip():
        return None
    return platform, uid


def _line(c: dict, ref: str, refs: dict[str, str], author_ref: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ref": ref,
        "likes": c.get("likes"),
        "time": _relative(c) or (c.get("publish_time") or "")[:16].replace("T", " ") or None,
        "author": ((c.get("author") or {}).get("name")) or None,
        "text": _text(c.get("content")),
    }
    if author_ref:
        out["author_ref"] = author_ref
    rc = _reply_count(c)
    if rc:
        out["replies"] = rc
    if c.get("parent_id"):
        out["reply_to"] = c["parent_id"]
        parent = refs.get(str(c["parent_id"]))
        if parent and parent != ref:
            out["parent_ref"] = parent
    return out


def mask_digest_authors(digest: dict | None) -> None:
    """Clear display-name fields in a response. Free text and URLs are unchanged."""
    if not isinstance(digest, dict):
        return
    repeated = (digest.get("stats") or {}).get("repeat_authors") or []
    for rows in ([digest.get("post")], digest.get("top_comments") or [], digest.get("others") or [], repeated):
        for row in rows:
            if isinstance(row, dict) and "author" in row:
                row["author"] = None


def digest_url(platform: str | None, url: str | None) -> str | None:
    """Keep the note identity without copying Xiaohongshu navigation tokens into a digest."""
    if platform == "xiaohongshu" and url:
        return url.partition("?")[0].partition("#")[0]
    return url


def _post(p: dict | None) -> dict[str, Any] | None:
    if not isinstance(p, dict):
        return None
    return {
        "id": p.get("id"),
        "title": _text(p.get("title") or p.get("content"), 200),
        "author": (p.get("author") or {}).get("name"),
        "url": digest_url(p.get("platform"), p.get("url")),
        "publish_time": p.get("publish_time"),
        "metrics": {k: v for k, v in (p.get("metrics") or {}).items() if v is not None},
    }


def comment_digest(comments: list[dict], post: dict | None = None, top_n: int = TOP_N, *, list_total: int | None = None) -> dict[str, Any]:
    """Rank text comments with known likes, then list unrated text in collection order.
    Stats cover all unique records, including replies and comments without text."""
    seen: set[str] = set()
    uniq = []
    for c in comments:
        cid = str(c.get("id") or "")
        if cid and cid in seen:
            continue
        seen.add(cid)
        uniq.append(c)

    likes = [c["likes"] for c in uniq if c.get("likes") is not None]
    without_likes = len(uniq) - len(likes)
    times = sorted(t for t in (c.get("publish_time") for c in uniq) if t)
    # References are scoped to this digest. Keep repeat_authors over all records,
    # including replies and stickers, separate from the text-only root counts.
    author_refs: dict[tuple[str, str], str] = {}
    names: dict[str, str] = {}
    authors: Counter[str] = Counter()
    for c in uniq:
        key = _account_key(c)
        if key is None:
            continue
        ref = author_refs.setdefault(key, f"A{len(author_refs) + 1}")
        authors[ref] += 1
        if name := c["author"].get("name"):
            names.setdefault(ref, name)
    days = Counter(t[:10] for t in times)
    texted = [c for c in uniq if _text(c.get("content"))]
    ranked = [c for c in texted if c.get("likes") is not None]
    ranked.sort(key=lambda c: (-c["likes"], c.get("publish_time") or ""))
    top_count = min(top_n, len(ranked))
    ranked.extend(c for c in texted if c.get("likes") is None)
    # A reply can outrank its parent. Assign digest-local references after ranking, before linking.
    rows = [(f"T{i}" if i <= top_count else f"O{i - top_count}", c) for i, c in enumerate(ranked, 1)]
    refs = {str(c["id"]): ref for ref, c in rows if c.get("id")}
    lines = []
    for ref, c in rows:
        key = _account_key(c)
        lines.append(_line(c, ref, refs, author_refs[key] if key else None))
    root_authors = [line.get("author_ref") for line in lines if not line.get("reply_to")]
    total_likes = sum(likes) if likes else None
    # A share requires complete, nonnegative counts. Some platforms report signed scores.
    top_share = None
    if total_likes and not without_likes and min(likes) >= 0:
        top_share = round(sum(sorted(likes, reverse=True)[:top_n]) / total_likes, 3)
    p = _post(post)
    post_total = (p or {}).get("metrics", {}).get("comments")
    approx = any(_relative(c) for c in uniq)

    stats: dict[str, Any] = {
        "fetched": len(uniq),
        "top_level": sum(1 for c in uniq if not c.get("parent_id")),
        "top_level_with_text": len(root_authors),
        "top_level_accounts": len(set(root_authors) - {None}),
        "top_level_without_author_ref": root_authors.count(None),
        "replies": sum(1 for c in uniq if c.get("parent_id")),
        "without_text": len(uniq) - len(texted),
        "without_likes": without_likes,
        "reported_total": post_total if post_total is not None else list_total,
        "reported_total_source": "post" if post_total is not None else "comment_list" if list_total is not None else None,
        "first": times[0] if times else None,
        "last": times[-1] if times else None,
        "likes": {
            "sum": total_likes,
            "max": max(likes) if likes else None,
            "median": statistics.median(likes) if likes else None,
            f"top{top_n}_share": top_share,
        },
        # relative times ("1 year ago") pile many comments onto one estimated day: no per-day counts then
        "busiest_days": None if approx else [{"day": d, "comments": n} for d, n in days.most_common(7)],
        "repeat_authors": [
            {"author": names.get(ref), "author_ref": ref, "comments": n}
            for ref, n in authors.most_common(TOP_AUTHORS) if n > 1
        ],
    }
    if approx:
        stats["time_note"] = "the site gives relative times only (e.g. '1 year ago'): first/last are estimates and comment times are shown as the site wrote them"
    elif offset := _comment_time_offset(texted):
        stats["comment_time_offset"] = offset
    return {
        "post": p,
        "stats": stats,
        "top_comments": lines[:top_count],
        "others": lines[top_count:],
    }
