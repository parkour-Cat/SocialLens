# /// script
# requires-python = ">=3.12"
# dependencies = ["tzdata>=2025.1; sys_platform == 'win32'"]
# ///
"""Render dated digest rows locally. Compare instants in UTC, display in one zone."""

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def comment_minute(value, offset):
    # A date by itself must not turn into a fabricated midnight.
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d", value):
        return None
    if not isinstance(offset, str) or not re.fullmatch(r"[+-]\d\d:[0-5]\d", offset):
        return None
    try:
        return datetime.fromisoformat(value + offset).astimezone(UTC)
    except ValueError:
        return None


def timeline(payload, zone, published=None):
    cutoff = published.astimezone(UTC).replace(second=0, microsecond=0) if published else None
    entries = []
    for index, item in enumerate(payload if isinstance(payload, list) else [payload], 1):
        digest = item.get("data", item)
        stats = digest.get("stats", {})
        offset = None if stats.get("time_note") else stats.get("comment_time_offset")
        for key, prefix in (("top_comments", "T"), ("others", "O")):
            for number, row in enumerate(digest[key], 1):
                instant = comment_minute(row.get("time"), offset)
                entry = {
                    "sample": index,
                    "ref": row.get("ref") or f"{prefix}{number}",
                    "time": instant.astimezone(zone).isoformat(timespec="minutes") if instant else None,
                }
                if cutoff:
                    if instant is None or instant == cutoff:
                        entry["order"] = "unknown"
                    else:
                        entry["order"] = "before" if instant < cutoff else "after"
                entries.append(entry)
    return {
        "zone": str(zone),
        "published": published.astimezone(zone).isoformat() if published else None,
        "comments": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=argparse.FileType("r", encoding="utf-8"), default=sys.stdin)
    parser.add_argument("--zone", default="UTC", help="IANA name, e.g. Asia/Shanghai")
    parser.add_argument("--published", help="Exact candidate release with UTC offset, ISO 8601")
    args = parser.parse_args()
    try:
        zone = ZoneInfo(args.zone)
        published = (
            datetime.fromisoformat(args.published) if args.published else None
        )
        if published and published.utcoffset() is None:
            parser.error("--published requires a UTC offset")
        result = timeline(json.load(args.file), zone, published)
    except (ValueError, ZoneInfoNotFoundError, KeyError, TypeError, AttributeError, OverflowError):
        parser.error("Check the digest format, timezone and publication timestamp.")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
