"""Index candidate references within each SocialLens report. No network or model calls."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def index_theme(theme, quotes):
    out = {"label": theme["label"], "by_account": {}, "unknown_author": [], "replies": [],
           "opposition": [], "unresolved": []}
    for side in ("support", "opposition"):
        for ref in dict.fromkeys(theme.get(side, [])):
            row = quotes.get(ref)
            if not row or not row.get("text"):
                out["unresolved"].append(ref)
            elif side == "opposition":
                out["opposition"].append(ref)
            elif row.get("reply") or row.get("parent_ref"):
                out["replies"].append(ref)
            elif row.get("author_ref"):
                out["by_account"].setdefault(row["author_ref"], []).append(ref)
            else:
                out["unknown_author"].append(ref)
    return out


def summarize(payload):
    data = payload.get("data", payload)
    data = data.get("material", data)
    posts, failures, seen = [], [], set()
    duplicates = 0
    for group in data["results"]:
        platform = group["platform"]
        if group.get("error"):
            failures.append({"platform": platform, "code": group["error"]})
        for failure in group.get("failures", []):
            failures.append({"platform": platform, "post_id": failure["post_id"], "code": failure["code"]})
        for report in group["reports"]:
            post_id = report["post"].get("id")
            if not post_id or report.get("platform", platform) != platform:
                failures.append({"platform": platform, "code": "unverified_source"})
                continue
            key = (platform, post_id)
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            counts = Counter(q["ref"] for q in report["quotes"])
            quotes = {q["ref"]: q for q in report["quotes"] if counts[q["ref"]] == 1}
            posts.append({
                "platform": platform, "post_id": post_id,
                "complete": report.get("collect", {}).get("complete") is True,
                "limitations": report.get("limitations", []),
                "top_level_with_text": report.get("stats", {}).get("top_level_with_text"),
                "themes": [index_theme(theme, quotes) for theme in report["themes"]],
            })
    return {"posts": posts, "failures": failures, "duplicates": duplicates}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", nargs="?", type=Path, help="UTF-8 research_topics JSON, defaults to stdin")
    args = parser.parse_args()
    try:
        raw = args.report.read_bytes() if args.report else sys.stdin.buffer.read()
        print(json.dumps(summarize(json.loads(raw)), ensure_ascii=True, indent=2))
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        parser.error("Expected a SocialLens research_topics result or its bundled example.")
