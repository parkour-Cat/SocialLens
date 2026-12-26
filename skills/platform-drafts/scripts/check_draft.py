"""Check one local copy preview against explicit editorial constraints. No network or writes."""

import argparse
import json
import re
import sys
import unicodedata
from urllib.parse import unquote


# Local preview formats only. These are not platform submission requirements.
FORMATS = {
    "xiaohongshu": {"cards", "script"},
    "bilibili": {"script"},
    "douyin": {"script", "cards"},
    "kuaishou": {"script", "cards"},
    "weixin_mp": {"cards"},
    "weixin_channels": {"script"},
    "zhihu": {"cards"},
    "toutiao": {"cards"},
    "youtube": {"script"},
    "tiktok": {"script", "cards"},
    "instagram": {"cards", "script"},
    "x": {"thread"},
    "linkedin": {"cards"},
    "reddit": set(),
}
TITLED = {"xiaohongshu", "bilibili", "weixin_mp", "toutiao", "youtube", "reddit"}
POSITION = re.compile(r"(?:title|body|cover_text|script|(?:tags|cards|thread)\[(?:0|[1-9][0-9]*)\])")
TOKEN = re.compile(r"""(?<![a-z0-9_])(?:(?:xsec|access|refresh)[_-]?token|session[_-]?id)\\?["']?\s*[:=]""")
WEB_PATH = re.compile(r"""https?://[^\s<>"'?#,;()。、【】]+""")
LOCAL_PATH = re.compile(r"/(?:users|home)/|[a-z]:[\\/]users[\\/]")


def normalized(text):
    # Discard stray copy/paste separators only in comparisons. Keep emoji joiners.
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return unicodedata.normalize("NFKC", text).casefold().strip()


def sensitive(text):
    # Scan the decoded comparison copy, including query parameters. Only the
    # local-path test should ignore /users/ and /home/ inside a public web URL.
    decoded = normalized(unquote(text)) if "%" in text else text
    return TOKEN.search(decoded) or LOCAL_PATH.search(WEB_PATH.sub(" ", decoded))


def nonnegative(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a non-negative limit") from None
    if number < 0:
        raise argparse.ArgumentTypeError("expected a non-negative limit")
    return number


def check(draft, args):
    if not isinstance(draft, dict) or not isinstance(draft.get("platform"), str):
        raise ValueError("missing platform")
    platform = draft["platform"]
    if platform not in FORMATS:
        raise ValueError("unsupported platform")
    fields = {"platform", "title", "body", "tags", "cover_text"} | FORMATS[platform]
    if draft.keys() - fields:
        raise ValueError("unexpected field")
    copy = {"body": draft.get("body")}
    if platform in TITLED or "title" in draft:
        copy["title"] = draft.get("title")
    for key in ("cover_text", "script"):
        if key in draft:
            copy[key] = draft[key]
    for key in ("tags", "cards", "thread"):
        values = draft.get(key, [])
        if not isinstance(values, list):
            raise ValueError("expected a list")
        copy.update({f"{key}[{i}]": value for i, value in enumerate(values)})
    if any(not isinstance(value, str) or not normalized(value) for value in copy.values()):
        raise ValueError("missing or invalid text")
    for field, phrase in args.require_in + args.avoid_in:
        if not POSITION.fullmatch(field) or field.partition("[")[0] not in fields or not normalized(phrase):
            raise ValueError("invalid field constraint")

    issues = []
    tags = [normalized(tag).lstrip("#").strip() for tag in draft.get("tags", [])]
    if "" in tags or len(tags) != len(set(tags)):
        issues.append("empty or duplicate tag")
    counts = {"title": len(copy.get("title", "")), "body": len(copy["body"]), "tags": len(tags)}
    for key, count in counts.items():
        limit = getattr(args, "max_" + key)
        if limit is not None and count > limit:
            issues.append(f"{key} exceeds {limit} by {count - limit}")
    # In a thread, the body is the first post and the same per-post cap applies to replies.
    if args.max_body is not None:
        for i, post in enumerate(draft.get("thread", [])):
            if len(post) > args.max_body:
                issues.append(f"thread[{i}] exceeds {args.max_body} by {len(post) - args.max_body}")
    for i, phrase in enumerate(args.require, 1):
        if phrase not in copy.get("title", "") and phrase not in copy["body"]:
            issues.append(f"required phrase {i} missing from title/body")
    for i, (field, phrase) in enumerate(args.require_in, 1):
        if phrase not in copy.get(field, ""):
            issues.append(f"{field} missing required phrase {i}")
    for i, (field, phrase) in enumerate(args.avoid_in, 1):
        if normalized(phrase) in normalized(copy.get(field, "")):
            issues.append(f"{field} contains excluded phrase {i}")
    for key, value in copy.items():
        text = normalized(value)
        for i, phrase in enumerate(args.avoid, 1):
            if normalized(phrase) in text:
                issues.append(f"{key} contains excluded phrase {i}")
        if sensitive(text):
            issues.append(f"{key} may contain a credential or local path")
    return {"platform": draft["platform"], "counts": counts, "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("title", "body", "tags"):
        parser.add_argument("--max-" + key, type=nonnegative)
    for key in ("require", "avoid"):
        parser.add_argument("--" + key, action="append", default=[])
        parser.add_argument(
            "--" + key + "-in", action="append", nargs=2, metavar=("FIELD", "TEXT"), default=[]
        )
    args, extra = parser.parse_known_args()
    if extra:
        parser.error("Unexpected option or argument.")
    if any(not normalized(term) for term in args.require + args.avoid):
        parser.error("empty constraint")
    try:
        result = check(json.load(sys.stdin), args)
    except ValueError:
        parser.error("Invalid preview or constraint. Check JSON, platform, field names and nonempty text.")
    # Never echo copy, identifiers or the contents of a sensitive match.
    print(json.dumps(result, ensure_ascii=False))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
