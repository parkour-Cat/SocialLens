"""Describe one preselected topic from a SocialLens list. Read JSON via stdin, never access the network."""

import argparse
import json
import sys
import unicodedata
from datetime import date, datetime, timezone
from statistics import median


def identifier(value):
    if type(value) not in (str, int):
        return None
    text = str(value).strip()
    if not text.strip("0") or text.lower() in {"-1", "null", "none", "[deleted]", "[removed]"}:
        return None
    return text


def post_keys(items, indices, platform):
    # A later row can supply the BV -> aid mapping for two earlier references.
    keys = {i: identifier(items[i - 1].get("id")) for i in indices}
    if platform != "bilibili":
        return keys
    aliases = {}
    for i, key in keys.items():
        if not key:
            continue
        numeric = key.lower().removeprefix("av")
        if numeric.isdecimal():
            aliases[key] = numeric
        aid = identifier((items[i - 1].get("raw") or {}).get("aid"))
        if aid and aid.isdecimal() and aliases.setdefault(key, aid) != aid:
            raise ValueError("Inconsistent Bilibili alias")
    return {i: aliases.get(key, key) for i, key in keys.items()}


def utc_day(timestamp):
    try:
        instant = datetime.fromisoformat(timestamp)
        return instant.astimezone(timezone.utc).date() if instant.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def author_and_format(post, platform):
    author = post.get("author") or {}
    uid = identifier(author.get("id"))
    # On these platforms author.id is a mutable handle. Never mix it with a
    # stable ID, even if a handle happens to contain the same digits.
    stable = {"x": "rest_id", "tiktok": "user_id"}.get(platform)
    if author.get("platform", platform) != platform or (uid == author.get("name") and not author.get("url")):
        uid = None
    elif stable and uid:
        value = identifier((author.get("raw") or {}).get(stable))
        uid = (stable, value) if value else ("handle", uid)
    raw = post.get("raw") or {}
    kind = raw.get("kind") if platform == "zhihu" else None
    return uid, (post.get("type"), bool(raw.get("shorts")), kind)


def writing_refs(rows, field, platform):
    # A title-only card and a later detail may be the same post. Count each field
    # independently, without requiring a metric or repeating boilerplate.
    refs, keys, texts = [], set(), set()
    for ref, key, post in rows:
        text = post.get(field)
        if key in keys or not isinstance(text, str) or not text.strip():
            continue
        if field == "title" and (
            platform == "linkedin" or (platform == "zhihu" and not str(post["id"]).startswith("article:"))
        ):
            continue
        keys.add(key)
        normalized = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
        if normalized not in texts:
            refs.append(ref)
            texts.add(normalized)
    return refs


def compare(payload, args):
    if payload.get("error") or payload.get("success") is False:
        raise ValueError
    data = payload.get("data", payload)
    items = data["items"]
    if not isinstance(items, list) or data.get("error") or data.get("results") is not None:
        raise ValueError
    platform = data.get("platform") or payload.get("platform")
    if platform and platform != args.platform:
        raise ValueError
    indices = sorted(set(args.rows)) if args.rows else range(1, len(items) + 1)
    if any(i < 1 or i > len(items) for i in indices):
        raise ValueError
    keys = post_keys(items, indices, args.platform)
    account = None
    if args.account_row is not None:
        if not keys.get(args.account_row):
            raise ValueError
        account = author_and_format(items[args.account_row - 1], args.platform)
        if not account[0] or not account[1][0]:
            raise ValueError

    # get_query returns today's cached text and metrics alongside older snapshots.
    # Never fill a gap in those snapshots from the newer counters.
    historical = ("at" in data and "action" in data) or any("metrics_then" in p for p in items)
    metric_field = "metrics_then" if historical else "metrics"
    captured = utc_day(data.get("at")) if historical else None
    if historical and "at" in data and (not captured or (args.as_of and args.as_of != captured)):
        raise ValueError
    as_of = captured or args.as_of or datetime.now(timezone.utc).date()

    # Positions refer to the unmodified input list. Never print titles, links or account IDs.
    result = {
        "source": args.source,
        "metric": args.metric,
        "metric_field": metric_field,
        "as_of_utc": as_of.isoformat(),
        "days": args.days,
        "selected": len(indices),
        "mode": "ideas",
        "excluded": {},
        "sample": [],
    }
    authors, formats, seen = set(), set(), {}
    writing = []
    signed_score = args.platform == "reddit" and args.metric == "likes"
    for i, key in keys.items():
        post = items[i - 1]
        ref = f"P{i}"
        if (post.get("platform") or platform) != args.platform:
            raise ValueError
        if not key:
            result["excluded"][ref] = "unknown_post"
            continue
        uid, fmt = author_and_format(post, args.platform)
        if account and uid != account[0]:
            result["excluded"][ref] = "unmatched_author" if uid else "unknown_author"
            continue
        if account and fmt != account[1]:
            result["excluded"][ref] = "unmatched_format"
            continue
        estimated = (post.get("raw") or {}).get("published_text")
        day = None if estimated else utc_day(post.get("publish_time"))
        if day is None:
            result["excluded"][ref] = "unknown_date"
            continue
        age = (as_of - day).days
        if not 0 <= age < args.days:
            result["excluded"][ref] = "outside_window"
            continue
        if account:
            writing.append((ref, key, post))
        value = (post.get(metric_field) or {}).get(args.metric)
        measured = type(value) is int and (value >= 0 or signed_score)
        if key in seen:
            result["excluded"][ref] = "duplicate"
            first, original = seen[key]
            if measured and value != original:
                result.setdefault("metric_conflicts", {})[ref] = first
            continue
        if not measured:
            result["excluded"][ref] = "unknown_metric"
            continue
        # An incomplete copy must not disqualify a usable row later in the same input.
        seen[key] = ref, value
        authors.add(uid)
        formats.add(fmt)
        result["sample"].append({"ref": ref, "day_utc": day.isoformat(), "value": value})

    if account:
        result["writing"] = {f: writing_refs(writing, f, args.platform) for f in ("title", "content")}
    sample = result["sample"]
    values = [row["value"] for row in sample]
    # Five is a presentation guard, not a claim of significance. Never use a discovery feed as a baseline.
    order = (data.get("params") or {}).get("order") or data.get("order")
    unsorted_by_popularity = {"bilibili": "pubdate", "reddit": "new", "zhihu": "articles"}
    if (
        args.source != "creator"
        or "quota" in data
        or "keyword" in data
        or (order and order != unsorted_by_popularity.get(args.platform))
        or data.get("action", "get_user_posts") != "get_user_posts"
    ):
        result["reason"] = "selected_feed"
    elif len(sample) < 5:
        result["reason"] = "small_sample"
    elif None in authors or len(authors) != 1:
        result["reason"] = "unmatched_author"
    elif len(formats) != 1 or not next(iter(formats))[0]:
        result["reason"] = "unmatched_format"
    elif len(set(values)) < 3 or max(values) == median(values):
        result["reason"] = "weak_contrast"
    else:
        center = median(values)
        high = max(sample, key=lambda row: row["value"])
        typical = min(sample, key=lambda row: (abs(row["value"] - center), row["value"]))
        result.update(mode="descriptive", median=center, high=high["ref"], typical=typical["ref"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", required=True)
    parser.add_argument("--source", required=True, choices=["search", "creator", "popular", "curated"])
    parser.add_argument(
        "--metric", required=True, choices=["likes", "comments", "collects", "shares", "views"]
    )
    parser.add_argument(
        "--rows", nargs="+", type=int, help="One-based rows selected on topic, before looking at metrics"
    )
    parser.add_argument(
        "--account-row", type=int, help="Match the author and format of this verified selected row"
    )
    parser.add_argument("--as-of", type=date.fromisoformat, help="UTC date, defaults to query day or today")
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    if args.days <= 0:
        parser.error("--days must be positive")
    try:
        report = compare(json.load(sys.stdin), args)
    except (ValueError, TypeError, AttributeError, KeyError):
        parser.error("Expected one successful SocialLens post list matching the platform and selected rows.")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
