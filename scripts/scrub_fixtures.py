"""Stage scrubbed recordings for review outside the committed fixture directory.

Raw recordings (scripts/sample_*.py) land in backend/tests/fixtures_raw/<platform>/, which is
git-ignored: they hold real people's ids, names, avatars and comments, and for logged-in
platforms the recording account's own data. Review the output under fixtures_review/
before copying individual approved files into backend/tests/fixtures/<platform>/.

What it does, per platform rule set:
- user ids -> random numbers of the same length (consistent across files of one run, not
  derivable from the original); names -> 用户1, 用户2, ...; avatars -> one placeholder image;
  signatures, birthdays, schools and other personal text -> cleared; comment bodies and
  free-text descriptions -> placeholder text. Structure, types and formats are kept, so the
  parsers see the same shapes.
- every collected name and id is then replaced wherever else it appears (@mentions, URLs,
  medal names), and the output is checked for leftovers: any original name or id still present
  aborts the run without writing.
- lists of objects are cut to MAX_LIST entries to keep the fixtures small.

Usage:
  uv run --project backend python scripts/scrub_fixtures.py bilibili
  uv run --project backend python scripts/scrub_fixtures.py --structure-only all
Only platforms with a rule set below are accepted, so nothing is copied unscrubbed.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import string
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "backend" / "tests" / "fixtures_raw"
OUT = REPO / "backend" / "tests" / "fixtures_review"
MAX_LIST = 10

# Only fixed field names survive a structure export. Some payloads use usernames,
# URLs or account IDs as object keys, so stripping values alone is insufficient.
SHAPE_KEYS = frozenset({
    "data", "body", "result", "results", "status", "code", "status_code", "success", "message", "items", "list", "cursor", "has_more", "hasMore",
    "id", "type", "title", "content", "author", "user", "name", "nickname", "user_id", "uid", "url", "text", "info", "comments", "replies",
    "comment_count", "reply_count", "likes", "like_count", "create_time", "time", "count", "total", "page", "next", "offset",
    "video", "image", "images", "media", "detail", "post", "profile", "owner", "header", "tags", "metrics", "note", "note_id",
    "aweme_id", "cid", "sub_comments", "user_info", "reply_comment", "digg_count", "commentId", "properties", "toolbar",
    "contents", "continuationItems", "commentThreadRenderer", "commentRenderer", "onResponseReceivedEndpoints",
})
PRIVATE_FIELD = re.compile(
    r"cookie|authorization|session|password|access[-_]?token|refresh[-_]?token|auth_token|csrf"
    r"|^ct0$|SESSDATA|bili_jct|DedeUserID|sid_guard|^headers$|^request_headers$"
    r"|feedbackToken|trackingParams|visitorData|loggingDirectives", re.IGNORECASE,
)
PRIVATE_TEXT = re.compile(
    r"SESSDATA|bili_jct|DedeUserID|web_session|sessionid|passport_csrf|sid_guard|csrftoken|ct0|auth_token"
    r'|"authorization"|"cookie"|"set-cookie"|access[-_]?token|refresh[-_]?token|x-csrf-token|\bbearer\s+\S+', re.IGNORECASE,
)


def structure(value: Any, depth: int = 0) -> Any:
    """Retain field types and the first list element, never original scalar values."""
    if depth >= 15:
        return type(value).__name__
    if isinstance(value, dict):
        return {
            key if key in SHAPE_KEYS else f"field_{i}": structure(item, depth + 1)
            for i, (key, item) in enumerate(value.items())
            if not PRIVATE_FIELD.search(key)
        }
    if isinstance(value, list):
        return [structure(value[0], depth + 1)] if value else []
    return type(value).__name__


@dataclass(frozen=True)
class Rules:
    id_keys: frozenset[str]  # numeric user ids (int or digit string)
    name_keys: frozenset[str]  # user display names, wherever they appear
    user_parents: frozenset[str]  # objects whose plain `name` is a user's name
    avatar_keys: frozenset[str]
    avatar_placeholder: str
    clear_keys: frozenset[str]  # personal text: emptied
    clear_parents: frozenset[str]  # objects whose string fields are all emptied (school, profession)
    text_keys: dict[str, str]  # free text -> placeholder prefix; key or "parent.key"
    name_maps: frozenset[str] = field(default_factory=frozenset)  # {name: id} dicts (@mentions)
    fixed: dict[str, Any] = field(default_factory=dict)  # key -> constant (e.g. sex -> undisclosed)
    str_id_keys: frozenset[str] = field(default_factory=frozenset)  # non-numeric user ids / handles / slugs
    id_prefixes: dict[str, str] = field(default_factory=dict)  # key -> required prefix for generated fake str ids
    token_keys: frozenset[str] = field(default_factory=frozenset)  # access/context tokens (e.g. xsec_token)
    avatar_url_parents: frozenset[str] = field(default_factory=frozenset)  # objects/subtrees whose URLs are avatars


RULES: dict[str, Rules] = {
    "bilibili": Rules(
        id_keys=frozenset({"mid", "mid_str", "uid", "pay_mid", "roomid", "room_id"}),
        name_keys=frozenset({"uname", "author"}),
        user_parents=frozenset({"owner", "card", "member", "members", "info"}),
        avatar_keys=frozenset({"face", "avatar", "upic", "uface", "user_cover"}),
        avatar_placeholder="https://i0.hdslb.com/bfs/face/member/noface.jpg",
        clear_keys=frozenset({"sign", "usign", "birthday"}),
        clear_parents=frozenset({"school", "profession"}),
        text_keys={"content.message": "示例评论", "desc": "示例简介", "description": "示例简介", "raw_text": "示例简介", "data.desc": "示例简介"},
        name_maps=frozenset({"at_name_to_mid"}),
        fixed={"sex": "保密"},
    ),
    "xiaohongshu": Rules(
        id_keys=frozenset({"red_id", "redId"}),
        str_id_keys=frozenset({"user_id", "userId"}),
        name_keys=frozenset({"nickname", "nick_name", "nickName"}),
        user_parents=frozenset({"user", "user_info", "basicInfo", "users"}),
        avatar_keys=frozenset({"avatar", "image", "images", "imageb"}),
        avatar_placeholder="https://sns-avatar-qc.xhscdn.com/avatar/placeholder.jpg",
        clear_keys=frozenset({"desc", "sub_title", "ip_location", "ipLocation"}),
        clear_parents=frozenset(),
        text_keys={"content": "示例评论", "title": "示例标题", "display_title": "示例标题", "displayTitle": "示例标题"},
        token_keys=frozenset({"xsec_token", "xsecToken"}),
    ),
    "douyin": Rules(
        id_keys=frozenset({"uid", "user_id"}),
        str_id_keys=frozenset({"sec_uid", "secUid", "unique_id", "uniqueId"}),
        id_prefixes={"sec_uid": "MS4wLjAB", "secUid": "MS4wLjAB"},
        name_keys=frozenset({"nickname"}),
        user_parents=frozenset({"author", "user", "user_info"}),
        avatar_keys=frozenset({"avatar300Url", "avatarUrl"}),
        avatar_url_parents=frozenset({"avatar_larger", "avatar_medium", "avatar_thumb"}),
        avatar_placeholder="https://p3-pc.douyinpic.com/aweme/100x100/placeholder.jpeg",
        clear_keys=frozenset({"signature", "ip_location", "ipLocation", "ip_label", "city", "custom_verify", "customVerify"}),
        clear_parents=frozenset(),
        text_keys={"desc": "示例文案", "text": "示例评论"},
    ),
    "youtube": Rules(
        id_keys=frozenset(),
        str_id_keys=frozenset({"channelId", "externalId", "browseId"}),
        id_prefixes={"channelId": "UC", "externalId": "UC", "browseId": "UC"},
        name_keys=frozenset({"displayName", "author"}),
        user_parents=frozenset({"ownerText", "authorText", "channelMetadataRenderer"}),
        avatar_keys=frozenset({"avatarThumbnailUrl"}),
        avatar_url_parents=frozenset({"avatar", "authorThumbnail"}),
        avatar_placeholder="https://yt3.ggpht.com/placeholder.jpg",
        token_keys=frozenset({"token", "continuation"}),
        clear_keys=frozenset({"shortDescription", "description", "keywords"}),
        clear_parents=frozenset(),
        text_keys={"content": "示例评论"},
    ),
    "x": Rules(
        id_keys=frozenset({"rest_id"}),
        str_id_keys=frozenset({"screen_name"}),
        name_keys=frozenset(),
        user_parents=frozenset({"core", "legacy"}),
        avatar_keys=frozenset({"image_url", "profile_image_url_https"}),
        avatar_placeholder="https://abs.twimg.com/sticky/default_profile_images/default_profile_normal.png",
        clear_keys=frozenset({"description", "location"}),
        clear_parents=frozenset(),
        text_keys={"full_text": "示例推文"},
    ),
    "zhihu": Rules(
        id_keys=frozenset(),
        str_id_keys=frozenset({"url_token", "urlToken"}),
        name_keys=frozenset(),
        user_parents=frozenset({"author", "member", "users"}),
        avatar_keys=frozenset({"avatar_url", "avatarUrl", "avatar_url_template", "avatarUrlTemplate"}),
        avatar_placeholder="https://picx.zhimg.com/v2-placeholder_{size}.jpg",
        clear_keys=frozenset({"headline"}),
        clear_parents=frozenset(),
        text_keys={"content": "示例正文", "excerpt": "示例摘要"},
    ),
}

_ALNUM = string.ascii_letters + string.digits


class Scrubber:
    def __init__(self, rules: Rules):
        self.r = rules
        self.ids: dict[str, str] = {}
        self.str_ids: dict[str, str] = {}
        self.tokens: dict[str, str] = {}
        self.names: dict[str, str] = {}
        self.avatars: set[str] = set()
        self.text_n = 0

    # ---- pass 1: collect what identifies people ----------------------------

    def _is_name(self, parent: str, key: str) -> bool:
        return key in self.r.name_keys or (key == "name" and parent in self.r.user_parents)

    def collect(self, o: Any, parent: str = "", in_avatar: bool = False) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                next_avatar = in_avatar or (k in self.r.avatar_url_parents)
                if k in self.r.id_keys and _id_like(v):
                    self._fake_id(str(v))
                elif k in self.r.str_id_keys and isinstance(v, str) and len(v) >= 3:
                    self._fake_str_id(k, v)
                elif k in self.r.token_keys and isinstance(v, str) and v.strip():
                    self._fake_token(v)
                elif self._is_name(parent, k) and isinstance(v, str) and v.strip():
                    self._fake_name(v)
                elif (k in self.r.avatar_keys or next_avatar) and _is_url(v) and _core(v) != _core(self.r.avatar_placeholder):
                    self.avatars.add(_core(v))  # the site's default "no face" image is not personal
                elif k in self.r.name_maps and isinstance(v, dict):
                    for n, i in v.items():
                        self._fake_name(n)
                        if _id_like(i):
                            self._fake_id(str(i))
                self.collect(v, k, next_avatar)
        elif isinstance(o, list):
            for x in o:
                if in_avatar and _is_url(x) and _core(x) != _core(self.r.avatar_placeholder):
                    self.avatars.add(_core(x))
                else:
                    self.collect(x, parent, in_avatar)

    def _fake_id(self, orig: str) -> str:
        if orig in ("0", "") or len(orig) < 3:
            return orig
        if orig not in self.ids:
            used = set(self.ids.values())
            while True:
                fake = str(secrets.randbelow(9) + 1) + "".join(str(secrets.randbelow(10)) for _ in range(len(orig) - 1))
                if fake != orig and fake not in used:
                    break
            self.ids[orig] = fake
        return self.ids[orig]

    def _fake_str_id(self, key: str, orig: str) -> str:
        if orig not in self.str_ids:
            prefix = self.r.id_prefixes.get(key, "")
            used = set(self.str_ids.values())
            body_len = max(6, len(orig) - len(prefix)) if prefix else len(orig)
            while True:
                if prefix:
                    fake = prefix + "".join(secrets.choice(_ALNUM) for _ in range(body_len))
                else:
                    fake = f"u_{secrets.token_hex(max(3, (len(orig) + 1) // 2))[:max(6, len(orig))]}"
                if fake != orig and fake not in used:
                    break
            self.str_ids[orig] = fake
        return self.str_ids[orig]

    def _fake_token(self, orig: str) -> str:
        if orig not in self.tokens:
            self.tokens[orig] = f"scrubbed_token_{len(self.tokens) + 1}"
        return self.tokens[orig]

    def _fake_name(self, orig: str) -> str:
        if orig not in self.names:
            self.names[orig] = f"用户{len(self.names) + 1}"
        return self.names[orig]

    # ---- pass 2: rewrite ---------------------------------------------------

    def rewrite(self, o: Any, parent: str = "", in_avatar: bool = False) -> Any:
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                if PRIVATE_FIELD.search(k):
                    continue
                out[self._key(k)] = self._value(parent, k, v, in_avatar or (k in self.r.avatar_url_parents))
            return out
        if isinstance(o, list):
            items = o[:MAX_LIST] if len(o) > MAX_LIST and all(isinstance(x, dict) for x in o) else o
            return [self.r.avatar_placeholder if (in_avatar and _is_url(x)) else self.rewrite(x, parent, in_avatar) for x in items]
        if isinstance(o, str):
            return self.r.avatar_placeholder if (in_avatar and _is_url(o)) else self._replace_all(o)
        # A string user ID can also appear as an integer in a list or nested event.
        if type(o) is int and str(o) in self.ids:
            return int(self.ids[str(o)])
        return o

    def _key(self, k: str) -> str:
        return self.names.get(k, self._replace_all(k))

    def _value(self, parent: str, k: str, v: Any, in_avatar: bool = False) -> Any:
        r = self.r
        if k in r.id_keys and _id_like(v):
            fake = self.ids.get(str(v), str(v))
            return int(fake) if isinstance(v, int) else fake
        if k in r.str_id_keys and isinstance(v, str) and len(v) >= 3:
            return self.str_ids.get(v, v)
        if k in r.token_keys and isinstance(v, str) and v.strip():
            return self.tokens.get(v, v)
        if self._is_name(parent, k) and isinstance(v, str) and v.strip():
            return self.names[v]
        if k in r.name_maps and isinstance(v, dict):
            return {self.names.get(n, n): (int(self.ids.get(str(i), str(i))) if isinstance(i, int) else self.ids.get(str(i), i)) for n, i in v.items()}
        if (k in r.avatar_keys or in_avatar) and _is_url(v):
            return r.avatar_placeholder
        if k in r.fixed and isinstance(v, str):
            return r.fixed[k]
        if (k in r.clear_keys or parent in r.clear_parents) and isinstance(v, str):
            return ""
        prefix = r.text_keys.get(f"{parent}.{k}") or r.text_keys.get(k)
        if prefix and isinstance(v, str) and v:
            self.text_n += 1
            return f"{prefix} {self.text_n}"
        return self.rewrite(v, k, in_avatar)

    def _replace_all(self, s: str) -> str:
        for orig, fake in self._name_order:
            if orig in s:
                s = s.replace(orig, fake)
        if self._avatar_re and self._avatar_re.search(s):  # copies in avatar frames, widgets, ...
            s = self._avatar_re.sub(self.r.avatar_placeholder, s)
        if self._token_re and self._token_re.search(s):
            s = self._token_re.sub(lambda m: self.tokens[m.group(0)], s)
        if self._str_id_re and self._str_id_re.search(s):
            s = self._str_id_re.sub(lambda m: self.str_ids[m.group(0)], s)
        if self._id_re and self._id_re.search(s):
            s = self._id_re.sub(lambda m: self.ids[m.group(0)], s)
        return s

    def freeze(self) -> None:
        # longest first, so a name that contains another is replaced whole
        self._name_order = sorted(((o, f) for o, f in self.names.items() if len(o) >= 2), key=lambda p: -len(p[0]))
        long_ids = sorted((i for i in self.ids if len(i) >= 5), key=len, reverse=True)
        self._id_re = re.compile(r"(?<!\d)(" + "|".join(map(re.escape, long_ids)) + r")(?!\d)") if long_ids else None
        str_ids = sorted((i for i in self.str_ids if len(i) >= 3), key=len, reverse=True)
        self._str_id_re = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(map(re.escape, str_ids)) + r")(?![A-Za-z0-9_])") if str_ids else None
        tokens = sorted((t for t in self.tokens if len(t) >= 4), key=len, reverse=True)
        self._token_re = re.compile("(" + "|".join(map(re.escape, tokens)) + ")") if tokens else None
        self._avatar_re = re.compile(r"(?:https?:)?//(?:" + "|".join(map(re.escape, sorted(self.avatars, key=len, reverse=True))) + ")") if self.avatars else None

    # ---- leak check --------------------------------------------------------

    def leaks(self, text: str) -> list[str]:
        found = [f"name {o!r}" for o, _ in self._name_order if o in text]
        found += [f"avatar {a}" for a in self.avatars if a in text]
        if self._id_re:
            found += sorted({f"id {m.group(0)}" for m in self._id_re.finditer(text)})
        if self._str_id_re:
            found += sorted({f"str_id {m.group(0)}" for m in self._str_id_re.finditer(text)})
        if self._token_re:
            found += sorted({f"token {m.group(0)}" for m in self._token_re.finditer(text)})
        return found


def _core(url: str) -> str:
    """URL without its scheme, so http://x, https://x and //x compare equal."""
    return url.split("//", 1)[-1]


def _is_url(v: Any) -> bool:
    return isinstance(v, str) and v.startswith(("http", "//"))


def _id_like(v: Any) -> bool:
    return (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, str) and v.isdigit())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("platform")
    ap.add_argument("--structure-only", action="store_true", help="Write anonymous shapes only, for one platform or all")
    a = ap.parse_args()
    if not re.fullmatch("[a-z_]+", a.platform):
        ap.error("invalid platform name")
    if a.structure_only:
        sources = sorted(RAW.iterdir()) if a.platform == "all" else [RAW / a.platform]
        count = 0
        for src in sources:
            if not src.is_dir() or src.is_symlink() or src.is_junction():
                continue
            for file in sorted(src.glob("*.json")):
                if not re.fullmatch("[a-z0-9_]+[.]json", file.name):
                    sys.exit("refusing an unexpected recording filename")
                target = OUT / "structures" / src.name / file.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shape = structure(json.loads(file.read_text(encoding="utf-8")))
                target.write_text(json.dumps(shape, indent=2) + "\n", encoding="utf-8")
                count += 1
        if not count:
            sys.exit("no recordings found")
        print(f"{count} structural summaries written to {OUT / 'structures'}")
        return
    rules = RULES.get(a.platform)
    if rules is None:
        sys.exit(f"no scrub rules for {a.platform!r} yet (have: {', '.join(RULES)}); add a Rules entry before committing its fixtures")
    src = RAW / a.platform
    files = sorted(src.glob("*.json"))
    if not files:
        sys.exit(f"no raw recordings in {src}; run the sample script first")

    s = Scrubber(rules)
    docs = {f.name: json.loads(f.read_text(encoding="utf-8")) for f in files}
    for d in docs.values():
        s.collect(d)
    s.freeze()
    out = {name: json.dumps(s.rewrite(d), ensure_ascii=False, indent=2) + "\n" for name, d in docs.items()}

    unsafe = [name for name, text in out.items() if PRIVATE_TEXT.search(text) or s.leaks(text)]
    if unsafe:
        sys.exit(f"refusing to write: possible private data in {len(unsafe)} file(s); review the rules")

    dst = OUT / a.platform
    dst.mkdir(parents=True, exist_ok=True)
    for name, text in out.items():
        (dst / name).write_text(text, encoding="utf-8")
        print(f"  {name:24} {(src / name).stat().st_size // 1024:5} KB -> {len(text.encode()) // 1024:4} KB")
    print(f"{a.platform}: {len(s.ids)} ids, {len(s.names)} names, {s.text_n} texts replaced -> {dst}")


if __name__ == "__main__":
    main()
