"""Evidence-linked comment reports and bounded, independent platform samples."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..digest import DIGEST_WAIT_S
from ..models.errors import ErrorCode, SocialLensError
from ..research.common import bad
from ..research.report import analyze
from ..research.topics import compare
from .data import _adapter, _run, comment_digest_by_link, load_comment_digest
from .deps import ok, state


router = APIRouter(prefix="/research", tags=["research"])
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Platform = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,32}$")]


class Sampling(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    focus: list[Term] = Field(default_factory=list, max_length=8)
    limit: int = Field(200, ge=1, le=1000)
    max_pages: int = Field(20, ge=1, le=100)


class ReportRequest(Sampling):
    url: str | None = Field(None, min_length=1, max_length=2000)
    platform: Platform | None = None
    post_id: str | None = Field(None, min_length=1, max_length=256)
    xsec_token: str | None = Field(None, max_length=2048)
    digest: dict | None = None
    mode: int | None = Field(None, ge=2, le=3)


@router.post("/report")
async def comment_report(request: Request, body: ReportRequest):
    """Report on one post link, platform and ID, or an offline comment digest. No external AI service."""
    if bool(body.platform) != bool(body.post_id) or sum((bool(body.url), bool(body.platform), body.digest is not None)) != 1:
        raise bad("Supply one post link, a platform and post ID, or one saved comment digest")
    if body.digest is not None:
        sample = body.digest
    elif body.url:
        sample = await comment_digest_by_link(
            request, body.url, body.limit, body.max_pages, body.mode, True, DIGEST_WAIT_S, True,
        )
    else:
        sample = await load_comment_digest(
            request, body.platform, body.post_id, body.limit, body.max_pages, body.mode, body.xsec_token,
            include_post=True, wait_s=DIGEST_WAIT_S, hide_authors=True,
        )
    return ok(analyze(sample, body.focus))


class TopicRequest(Sampling):
    keyword: str = Field(min_length=1, max_length=120)
    platforms: list[Platform] = Field(default_factory=lambda: ["xiaohongshu", "douyin", "bilibili", "youtube"],
                                      min_length=1, max_length=4)
    posts_per_platform: int = Field(1, ge=1, le=3)
    limit: int = Field(40, ge=1, le=200)
    max_pages: int = Field(2, ge=1, le=5)


async def _sample_platform(request: Request, body: TopicRequest, platform: str) -> dict:
    """Use the ordinary queue, stop on a platform pause and keep the evidence already retrieved."""
    entry = {"platform": platform, "reports": [], "found": 0, "error": None, "failures": []}
    try:
        adapter = _adapter(request, platform)
        if not all(adapter.capability(k) for k in ("search_posts", "get_comments")):
            raise SocialLensError(ErrorCode.UNSUPPORTED)
        state(request).tasks.note_context(platform, "topic_research")
        search = await _run(request, platform, "search_posts", {"keyword": body.keyword}, "posts", source="topic_research")
        posts = {}
        for post in search["data"]["items"]:
            if post.get("id"):
                posts.setdefault(str(post["id"]), post)
        entry["found"] = len(posts)
        for post_id, post in list(posts.items())[:body.posts_per_platform]:
            if await request.is_disconnected():
                entry["error"] = "cancelled"
                break
            try:
                raw = post.get("raw")
                token = raw.get("xsec_token") if platform == "xiaohongshu" and isinstance(raw, dict) else None
                sample = await load_comment_digest(
                    request, platform, post_id, body.limit, body.max_pages, None, token, include_post=False,
                    wait_s=DIGEST_WAIT_S, hide_authors=True, search_post=post,
                )
                report = analyze(sample, body.focus)
                entry["reports"].append(report)
                meta = report["collect"]
                if meta["error"] or meta["status"] != "done":
                    entry["error"] = meta["error"] or meta["status"]
                    break
            except SocialLensError as e:
                entry["failures"].append({"post_id": post_id, "code": e.code.value})
                if e.code != ErrorCode.NOT_FOUND:
                    entry["error"] = e.code.value
                    break
    except SocialLensError as e:
        entry["error"] = e.code.value
    except Exception:
        # Keep platform data and exception contents out of the other reports.
        entry["error"] = ErrorCode.INTERNAL.value
    return entry


@router.post("/topics")
async def research_topics(request: Request, body: TopicRequest):
    """Read comments on the first distinct search results, grouped by site and post."""
    platforms = list(dict.fromkeys(body.platforms))
    for pid in platforms:
        _adapter(request, pid)
    results = await asyncio.gather(*(_sample_platform(request, body, p) for p in platforms))
    return ok(compare(body.keyword, list(results), source="search"))


class DigestComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    keyword: str = Field(min_length=1, max_length=120)
    focus: list[Term] = Field(default_factory=list, max_length=8)
    digests: list[dict] = Field(min_length=2, max_length=12)


@router.post("/compare")
def compare_saved(body: DigestComparison):
    """Compare user-selected digests offline. Never count an imported source twice."""
    seen, results = set(), {}
    for digest in body.digests:
        report = analyze(digest, body.focus)
        platform, post_id = report["platform"], report["post"]["id"]
        if not platform or not post_id or (platform, post_id) in seen:
            raise bad("Choose different posts. Each digest needs a platform and post ID.")
        seen.add((platform, post_id))
        group = results.setdefault(platform, {"platform": platform, "reports": [], "found": 0, "error": None, "failures": []})
        group["reports"].append(report)
        group["found"] += 1
    return ok(compare(body.keyword, list(results.values()), source="imported"))
