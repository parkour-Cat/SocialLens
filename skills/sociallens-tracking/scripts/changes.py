"""Summarize comparable observations of one tracked account, with no website access."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def summarize(payload):
    data = payload.get("data", payload)
    data = data.get("material", data)
    history, changed, checks = {}, set(), []
    for run in sorted(data["runs"], key=lambda r: r["checked_at"]):
        stamp = run["checked_at"]
        check = {"checked_at": stamp, "error": run.get("error"), "baseline": bool(run.get("baseline")),
                 "has_more": run.get("has_more"), "count": None, "newly_seen": [], "changes": [],
                 "incomparable": []}
        checks.append(check)
        if run.get("error"):
            continue
        check["count"] = len(run["items"])
        for item in run["items"]:
            post_id = item["id"]
            previous_at = item.get("previous_at")
            previous = history.get((post_id, previous_at))
            current = item.get("metrics", {})
            history[post_id, stamp] = current
            if check["baseline"] or item["state"] == "baseline":
                continue
            if item["state"] == "new":
                check["newly_seen"].append({"id": post_id, "publish_time": item.get("publish_time")})
                continue
            # previous_at may predate this window. Keep only comparable deltas, never impute zeros.
            delta = {}
            for key, value in item.get("delta", {}).items():
                if not previous_at or type(value) is not int or not value or type(current.get(key)) is not int:
                    continue
                if previous is not None and (type(previous.get(key)) is not int or current[key] - previous[key] != value):
                    continue
                delta[key] = value
            missing = sorted(previous.keys() - current.keys()) if previous is not None else None
            row = {"id": post_id, "previous_at": previous_at, "delta": delta, "missing_metrics": missing,
                   "metrics": {key: current[key] for key in delta}}
            if delta and item["state"] == "changed":
                check["changes"].append(row)
                changed.add(post_id)
            elif missing or item["state"] == "changed" or not previous_at:
                check["incomparable"].append(row)
    return {"platform": data["platform"], "first_page_only": True, "checks": checks, "changed_posts": len(changed)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", nargs="?", type=Path, help="UTF-8 tracked_accounts JSON, defaults to stdin")
    args = parser.parse_args()
    try:
        raw = args.report.read_bytes() if args.report else sys.stdin.buffer.read()
        print(json.dumps(summarize(json.loads(raw)), ensure_ascii=True, indent=2))
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        parser.error("Expected one SocialLens tracked account with runs or its bundled example.")
