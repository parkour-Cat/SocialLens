"""YouTube adapter. Navigate strategy; first screens come from ytInitialData. Notes: docs/platforms/youtube.md"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from ...models.errors import ErrorCode, SocialLensError
from ..base import Capability, PlatformAdapter, RateLimit
from ..bilibili.cursor import decode_cursor
from . import parsers

SITE = "https://www.youtube.com"
_USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def _extract_player_response(html_text: str) -> dict[str, Any] | None:
    """Extract ytInitialPlayerResponse JSON object from YouTube watch page HTML."""
    m = re.search(r"(?:var\s+)?ytInitialPlayerResponse\s*=\s*", html_text)
    if not m:
        return None
    start = html_text.find("{", m.end())
    if start == -1:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(html_text, start)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


def _pick_caption_track(tracks: list[dict[str, Any]], lang: str | None = None) -> dict[str, Any] | None:
    """Select the best caption track: matching lang if given, else manual before ASR."""
    valid = [t for t in tracks if isinstance(t, dict) and t.get("baseUrl")]
    if not valid:
        return None
    if lang:
        want = lang.lower().strip()
        exact = [t for t in valid if str(t.get("languageCode") or "").lower() == want]
        if exact:
            manual = [t for t in exact if t.get("kind") != "asr"]
            return manual[0] if manual else exact[0]
        prefix = [t for t in valid if str(t.get("languageCode") or "").lower().startswith(want.split("-")[0])]
        if prefix:
            manual = [t for t in prefix if t.get("kind") != "asr"]
            return manual[0] if manual else prefix[0]
    manual = [t for t in valid if t.get("kind") != "asr"]
    return manual[0] if manual else valid[0]


class YoutubeAdapter(PlatformAdapter):
    id = "youtube"
    name = "YouTube"
    home_url = f"{SITE}/"
    login_url = f"{SITE}/"
    login_hint = "打开 youtube.com，用 Google 账号登录（不登录也能看公开内容）"
    domains = ("www.youtube.com", "m.youtube.com")
    risk_level = "low"
    rate_limit = RateLimit(interval_s=2.0, jitter_s=1.0, page_loads=40)
    capabilities = {
        "echo": Capability("echo", "call", "Round-trip through a YouTube tab", 30000, internal=True),
        "search_posts": Capability("search_posts", "navigate", "Search videos", 60000),
        "search_users": Capability("search_users", "navigate", "Search channels", 60000),
        "get_post": Capability("get_post", "navigate", "Video detail by video id", 60000),
        "get_comments": Capability("get_comments", "navigate", "Comments of a video", 60000),
        "get_user": Capability("get_user", "navigate", "Channel by @handle or channel id", 60000),
        "get_user_posts": Capability("get_user_posts", "navigate", "Videos of a channel", 60000),
        "get_feed": Capability("get_feed", "navigate", "Home recommendations", 60000),
        "get_replies": Capability("get_replies", "navigate", "Replies under one comment via its replies continuation", 90000),
        "get_trending": Capability("get_trending", "navigate", "Trending videos (/feed/trending)", 60000),
        "get_transcript": Capability("get_transcript", "backend", "Video transcript / subtitles (prefers manual over auto captions; params: lang)", 60000),
        "get_streams": Capability("get_streams", "navigate", "streamingData of a video (progressive mp4 urls) for download", 60000, internal=True),
    }

    def build_params(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        p = dict(params)
        if action not in self.capabilities or action == "echo":
            return p
        if action == "get_transcript":
            return {k: v for k, v in {"id": p.get("id") or p.get("post_id"), "lang": p.get("lang")}.items() if v is not None}
        cursor = decode_cursor(p.pop("cursor")) if p.get("cursor") else {}
        passthrough = {k: v for k, v in p.items() if k.startswith("_") or k == "allow_anonymous"}
        if cursor.get("tab"):
            # comments / replies page through innertube continuation tokens instead of scrolling
            extra = {"token": cursor["token"]} if cursor.get("token") else {"more": True}
            if action == "get_replies":
                extra["comment_id"] = p.get("comment_id")
            return {**passthrough, "_strategy": "call", "_tab": cursor["tab"], **extra}
        url, page_params = self._entry_url(action, p)
        return {**passthrough, "_strategy": "navigate", "url": url, "page_action": action, "page_params": page_params, "keep_tab": action not in ("get_post", "get_user", "get_streams")}

    @staticmethod
    def _entry_url(action: str, p: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        kw = quote(str(p.get("keyword", "")))
        if action == "search_posts":
            return f"{SITE}/results?search_query={kw}&sp=EgIQAQ%253D%253D", {"keyword": p.get("keyword")}
        if action == "search_users":
            return f"{SITE}/results?search_query={kw}&sp=EgIQAg%253D%253D", {"keyword": p.get("keyword")}
        if action in ("get_post", "get_comments", "get_streams"):
            vid = str(p.get("id") or p.get("post_id") or "")
            return f"{SITE}/watch?v={vid}", {"id": vid}
        if action == "get_replies":
            vid = str(p.get("post_id") or "")
            return f"{SITE}/watch?v={vid}", {"id": vid, "comment_id": p.get("comment_id"), "token": p.get("token")}
        if action == "get_trending":
            return f"{SITE}/feed/trending", {}
        if action in ("get_user", "get_user_posts"):
            uid = str(p.get("id") or "")
            base = f"{SITE}/{uid}" if uid.startswith("@") else (f"{SITE}/channel/{uid}" if uid.startswith("UC") else f"{SITE}/@{uid}")
            return (base + ("/videos" if action == "get_user_posts" else "")), {"id": uid}
        return f"{SITE}/", {}

    def parse(self, action: str, raw: Any) -> Any:
        fn = getattr(parsers, f"parse_{action}", None)
        return fn(raw) if fn else raw

    async def fetch_backend(self, action: str, params: dict[str, Any], *, proxy: str | None = None) -> Any:
        if action != "get_transcript":
            return await super().fetch_backend(action, params, proxy=proxy)
        vid = str(params.get("id") or params.get("post_id") or "").strip()
        if not vid:
            raise SocialLensError(ErrorCode.BAD_REQUEST, "missing param: id")
        lang = str(params["lang"]).strip() if params.get("lang") else None
        watch_url = f"{SITE}/watch?v={quote(vid)}"
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0, proxy=proxy, headers={"user-agent": _USER_AGENT, "accept-language": "zh-CN,zh;q=0.9,en;q=0.8"}) as client:
                res = await client.get(watch_url)
                if res.is_success:
                    player = _extract_player_response(res.text) or {}
                    tracks = ((player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}).get("captionTracks") or []
                    picked = _pick_caption_track(tracks, lang)
                    if picked:
                        base_url = str(picked["baseUrl"])
                        fmt_url = base_url if "fmt=" in base_url else f"{base_url}{'&' if '?' in base_url else '?'}fmt=json3"
                        sub_res = await client.get(fmt_url)
                        fmt = "json3"
                        if not sub_res.is_success or not sub_res.text.strip():
                            sub_res = await client.get(base_url)
                            fmt = "xml"
                        if sub_res.is_success and sub_res.text.strip():
                            available = [str(t.get("languageCode")) for t in tracks if isinstance(t, dict) and t.get("languageCode")]
                            return {
                                "post_id": vid,
                                "format": fmt,
                                "language": picked.get("languageCode") or lang,
                                "source": "auto" if picked.get("kind") == "asr" else "manual",
                                "available_languages": list(dict.fromkeys(available)),
                                "payload": sub_res.text,
                            }
        except httpx.HTTPError:
            pass  # fall through to optional yt-dlp fallback

        from ...download import ytdlp_path

        ytdlp = ytdlp_path()
        if ytdlp:
            lang_spec = f"{lang},en.*,zh.*" if lang else "en.*,zh.*,all"
            with tempfile.TemporaryDirectory(prefix="sl_subs_") as td:
                cmd = [
                    ytdlp,
                    "--skip-download",
                    "--write-subs",
                    "--write-auto-subs",
                    "--sub-format",
                    "json3/vtt",
                    "--sub-langs",
                    lang_spec,
                    "-o",
                    str(Path(td) / "%(id)s.%(ext)s"),
                    watch_url,
                ]
                if proxy:
                    cmd.extend(["--proxy", proxy])
                try:
                    subprocess.run(cmd, capture_output=True, text=True, timeout=50, check=False)
                except (OSError, subprocess.SubprocessError):
                    pass
                files = sorted(Path(td).glob("*.json3")) or sorted(Path(td).glob("*.vtt"))
                if files:
                    chosen = files[0]
                    parts = chosen.name.split(".")
                    sub_lang = parts[-2] if len(parts) >= 3 else (lang or "unknown")
                    fmt = "json3" if chosen.suffix == ".json3" else "vtt"
                    return {
                        "post_id": vid,
                        "format": fmt,
                        "language": sub_lang,
                        "source": "auto",
                        "available_languages": list(dict.fromkeys(f.name.split(".")[-2] for f in files if len(f.name.split(".")) >= 3)),
                        "payload": chosen.read_text(encoding="utf-8", errors="replace"),
                    }

        raise SocialLensError(ErrorCode.NOT_FOUND, f"no subtitles available for YouTube video {vid}")

    async def download_sources(self, post: dict[str, Any], run: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
        """yt-dlp (best quality, merged with ffmpeg). The watch page's own progressive urls are kept
        behind mode=progressive for experiments: as of 2026-09 they answer 403 without a PO token."""
        from ...download import ytdlp_path

        url = post.get("url") or f"{SITE}/watch?v={post.get('id')}"
        if params.get("mode") != "progressive":
            if not ytdlp_path():
                raise SocialLensError(
                    ErrorCode.UNSUPPORTED,
                    "YouTube download needs yt-dlp: the watch page's stream urls are PO-token protected and answer 403 even from the page. "
                    "Install it into the backend env with `uv sync --extra download` (or put yt-dlp on PATH).",
                )
            return [{"index": 0, "type": "video", "url": url, "tool": "yt-dlp", "ext": "mp4"}]
        streams = await run("get_streams", {"id": post["id"]})  # mode=progressive: plain-url formats, usually 403 (2026-09)
        return parsers.pick_stream_source(streams)

