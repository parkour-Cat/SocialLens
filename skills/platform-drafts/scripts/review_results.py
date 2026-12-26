"""Review anonymous funnel counts or one SocialLens post history from stdin. Never infer causality."""

import argparse
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from fractions import Fraction

SCOPE = ("platform", "account", "format", "topic", "source", "traffic", "hours", "path")
COUNTS = ("base", "step", "goal")
PUBLIC = ("views", "likes", "comments", "collects", "shares")


def known(label):
    return isinstance(label, str) and label.strip().lower() not in {
        "",
        "unknown",
        "mixed",
        "n/a",
        "null",
        "未知",
        "不详",
        "混合",
        "未提供",
        "待确认",
        "-",
        "--",
        "—",
        "?",
    }


def valid_scope(field, value):
    if field == "hours":
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    if field == "traffic":
        return value in ("organic", "paid")
    if field == "path":
        return isinstance(value, list) and len(value) == 3 and all(map(known, value)) and len(set(value)) == 3
    return known(value)


def ratio(numerator, denominator, multiplier):
    if numerator is None or not denominator:
        return None
    return Fraction(numerator * multiplier, denominator)


def rates(row):
    if not isinstance(row, dict) or row.keys() - set(SCOPE + COUNTS):
        raise ValueError
    counts = [row.get(key) for key in COUNTS]
    observed = [n for n in counts if n is not None]
    if any(type(n) is not int or n < 0 for n in observed) or observed != sorted(observed, reverse=True):
        raise ValueError
    base, step, goal = counts
    return {
        "step_pct": ratio(step, base, 100),
        "goal_per_step_pct": ratio(goal, step, 100),
        "goal_per_1000": ratio(goal, base, 1000),
    }


def funnel(doc):
    if not isinstance(doc, dict) or doc.keys() - {"A", "B", "planned_change", "actual_changes"}:
        raise ValueError
    result = {key: rates(doc[key]) for key in ("A", "B") if key in doc}
    if not result:
        raise ValueError
    result["change_check"] = "unknown"
    if "A" not in doc or "B" not in doc:
        return result
    planned, actual = doc.get("planned_change"), doc.get("actual_changes")
    if known(planned) and isinstance(actual, list) and all(map(known, actual)):
        result["change_check"] = "matched" if actual == [planned] else "not_isolated"
    a, b = doc["A"], doc["B"]
    result["unmatched"] = [
        k
        for k in SCOPE
        if not valid_scope(k, a.get(k)) or not valid_scope(k, b.get(k)) or a.get(k) != b.get(k)
    ]
    if not result["unmatched"]:
        # Subtract exact ratios before rounding. Percentage differences use percentage points.
        delta = {}
        for key, first in result["A"].items():
            second = result["B"][key]
            delta[key.replace("_pct", "_pp")] = None if first is None or second is None else second - first
        result["delta"] = delta
    return result


def utc_time(timestamp):
    stamp = datetime.fromisoformat(timestamp)
    if not stamp.tzinfo:
        raise ValueError
    return stamp.astimezone(timezone.utc)


def history(doc, start, hours):
    if doc.get("success") is False or doc.get("error"):
        raise ValueError
    data = doc.get("data", doc)
    rows = data["snapshots"]
    if (
        data.get("kind") != "posts"
        or not data.get("platform")
        or not data.get("id")
        or data.get("error")
        or not isinstance(rows, list)
    ):
        raise ValueError
    result = {"possibly_truncated": len(rows) >= 200}
    if start is not None:
        start = utc_time(start)
        end = start + timedelta(hours=hours)
        if end <= start:
            raise ValueError
        result["window"] = {"from_utc": start.isoformat(), "through_utc": end.isoformat(), "selected": 0}
    series = {k: {} for k in PUBLIC}
    for row in rows:
        at = utc_time(row["at"])
        if start is not None:
            if not start <= at <= end:
                continue
            result["window"]["selected"] += 1
        if not isinstance(row["metrics"], dict):
            raise ValueError
        for key, points in series.items():
            value = row["metrics"].get(key)
            if value is None:
                continue
            if type(value) is not int or (
                value < 0 and not (key == "likes" and data["platform"] == "reddit")
            ):
                raise ValueError
            if points.setdefault(at, value) != value:
                raise ValueError
    metrics = {}
    for key, points in series.items():
        if not points:
            continue
        times = sorted(points)
        first_at, last_at = times[0], times[-1]
        metrics[key] = {
            "observations": len(times),
            "first_utc": first_at.isoformat(),
            "last_utc": last_at.isoformat(),
            "first": points[first_at],
            "last": points[last_at],
            "net": points[last_at] - points[first_at] if first_at != last_at else None,
            "seconds": (last_at - first_at).total_seconds() if first_at != last_at else None,
            "decreased": any(points[x] > points[y] for x, y in zip(times, times[1:]))
            if first_at != last_at
            else None,
        }
    result["metrics"] = metrics
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("funnel", "history"))
    parser.add_argument("--start", help="History only: ISO timestamp with UTC offset, inclusive")
    parser.add_argument("--hours", type=float, help="History only: elapsed hours from start, inclusive")
    args = parser.parse_args()
    if (args.start is None) != (args.hours is None) or (args.mode == "funnel" and args.start is not None):
        parser.error("Use --start and --hours together in history mode.")
    try:
        payload = json.load(sys.stdin)
        report = funnel(payload) if args.mode == "funnel" else history(payload, args.start, args.hours)
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        parser.error(
            "Check nested counts and scope for funnel, or post snapshots and UTC offsets for history."
        )
    # Only numerical results, field names and fixed status labels leave this script.
    print(json.dumps(report, default=lambda value: round(float(value), 6)))


if __name__ == "__main__":
    main()
