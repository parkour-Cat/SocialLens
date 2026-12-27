"""Build an evidence-linked report from a live or imported SocialLens digest."""

from __future__ import annotations

import re

from ..collect import compare_count
from .common import bad, clean_url, counter, error_code, post_info, text
from .themes import fingerprint, group_quotes, normalized, substantive

MAX_ROWS = 1000
MAX_THEMES = 12


def _obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def _quotes(data: dict) -> list[dict]:
    rows, seen = [], set()
    for field, prefix in (("top_comments", "T"), ("others", "O")):
        group = data.get(field, [])
        if not isinstance(group, list) or len(group) + len(rows) > MAX_ROWS:
            raise bad("Expected at most 1000 digest entries")
        for i, c in enumerate(group, start=1):
            if not isinstance(c, dict) or not isinstance(c.get("text"), str):
                raise bad("Each digest entry must contain text")
            content = text(c["text"], 300)
            if not content:
                continue
            ref = text(c.get("ref"), 16) or f"{prefix}{i}"
            if ref in seen or not re.fullmatch(r"[TO][1-9][0-9]{0,5}", ref):
                raise bad("Duplicate or invalid comment reference")
            seen.add(ref)
            author = text(c.get("author_ref"), 16)
            rows.append({
                "ref": ref, "text": content, "likes": c["likes"] if type(c.get("likes")) is int else None,
                "time": text(c.get("time"), 48) or None,
                "author_ref": author if re.fullmatch(r"A[1-9][0-9]{0,5}", author) else None,
                "reply": bool(c.get("reply_to") or c.get("parent_ref")),
                "parent_ref": text(c.get("parent_ref"), 16) or None,
            })
    for q in rows:
        if q["parent_ref"] not in seen or q["parent_ref"] == q["ref"]:
            q["parent_ref"] = None
    return rows


def analyze(sample: dict, focus: list[str] | None = None) -> dict:
    """Never treat a nickname, a reply, or a like as another independent request."""
    data = _obj(sample.get("data", sample))
    if "top_comments" not in data and "others" not in data:
        raise bad("Choose a SocialLens comment digest containing top_comments or others")
    quotes = _quotes(data)
    roots = [q for q in quotes if not q["reply"]]
    stats, collect = _obj(data.get("stats")), _obj(data.get("collect"))
    raw_post, resolved = _obj(data.get("post")), _obj(data.get("resolved"))
    post = post_info(raw_post)
    post["id"] = post["id"] or text(resolved.get("id"), 256)
    post["url"] = post["url"] or clean_url(resolved.get("url"))
    platform = text(sample.get("platform") or resolved.get("platform") or raw_post.get("platform"), 48)
    fetched = max(len(quotes), counter(stats.get("fetched")) or 0)
    without_text = counter(stats.get("without_text")) or 0
    missing_rows = fetched != len(quotes) + without_text
    list_total = counter(collect.get("total"))
    post_total = counter(collect.get("post_total"))
    if post_total is None:
        post_total = counter(post["metrics"].get("comments"))
    if post_total is None and stats.get("reported_total_source") != "comment_list":
        post_total = counter(stats.get("reported_total"))
    if list_total is None and stats.get("reported_total_source") == "comment_list":
        list_total = counter(stats.get("reported_total"))
    comparison = compare_count(fetched, post_total, list_total)
    status = text(collect.get("status"), 32) or "unknown"
    stop = text(collect.get("stopped_by"), 32) or "unknown"
    err = error_code(collect.get("error"))
    ended = stop == "no_more" and status == "done" and not err
    usable = {fingerprint(q["text"]) for q in roots if substantive(q["text"])}
    accounts = {q["author_ref"] for q in roots if q["author_ref"]}
    reasons = []
    if len(roots) < 20:
        reasons.append("small_sample")
    elif len(usable) < 20 or (len(accounts) == 1 and all(q["author_ref"] for q in roots)):
        reasons.append("concentrated")
    if missing_rows:
        reasons.append("missing_rows")
    if status in {"running", "queued", "failed", "cancelled"} or err or stop in {"error", "cancelled"}:
        reasons.append("interrupted")
    unique_terms = {}
    for term in focus or []:
        if term.strip():
            unique_terms.setdefault(normalized(term), term.strip())
    terms = list(unique_terms.values())
    themes = group_quotes(quotes, terms)
    for theme in themes:
        repeated = theme["accounts"] >= 2 and theme["distinct_texts"] >= 2
        theme["action"] = "candidate" if repeated and not reasons else "verify"
        if not theme["support"]:
            theme["action"] = "counter"
    if not reasons:
        themes.sort(key=lambda t: (t["action"] != "candidate", -t["accounts"], -t["roots"]))
    if len(themes) > MAX_THEMES:
        # Keep repeated themes visible without presenting a ranking for small samples.
        themes = [t for t in themes if t["roots"] > 1] + [t for t in themes if t["roots"] <= 1]
    return {
        "platform": platform, "post": post, "post_error": error_code(data.get("post_error")),
        "stats": {
            "fetched": fetched, "top_level_with_text": len(roots), "top_level_accounts": len(accounts),
            "top_level_without_author_ref": sum(not q["author_ref"] for q in roots),
            "replies": max(len(quotes) - len(roots), min(counter(stats.get("replies")) or 0, fetched - len(roots))),
            "without_text": min(without_text, fetched), "reported_total": post_total if post_total is not None else list_total,
        },
        "collect": {
            "status": status, "stopped_by": stop, "error": err, "pagination_exhausted": bool(ended),
            "total": list_total, "post_total": post_total, "count": fetched, "count_comparison": comparison,
            "complete": bool(ended and not missing_rows and comparison == "matches_reported" and collect.get("complete") is True),
            **{k: counter(collect.get(k)) for k in ("limit", "max_pages", "pages")},
            "task_id": text(collect.get("task_id"), 64) or None,
        },
        "limited": bool(reasons), "limitations": reasons, "themes": themes[:MAX_THEMES],
        "quotes": quotes, "focus": terms, "method": "local_rules",
    }
