"""User-selected account tracking. Manual checks are the default."""

from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..models.errors import ErrorCode, SocialLensError
from ..research.common import bad
from .data import _adapter
from .deps import ok, state
from .resolve import resolve_link

router = APIRouter(prefix="/tracking", tags=["tracking"])
Interval = Literal[0, 6, 12, 24, 168]


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    url: str | None = Field(None, max_length=2048)
    platform: str | None = Field(None, max_length=32)
    user_id: str | None = Field(None, max_length=256)
    label: str = Field("", max_length=100)
    interval_hours: Interval = 0
    xsec_token: str | None = Field(None, max_length=2048)


class AccountEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str | None = Field(None, min_length=1, max_length=100)
    interval_hours: Interval | None = None


@router.post("")
async def add_account(request: Request, body: Account):
    """Track a public creator profile link or platform user ID. An interval of 0 means manual checks only."""
    st = state(request)
    platform, user_id, token, url = body.platform, body.user_id, body.xsec_token, body.url
    if url:
        if platform or user_id:
            raise bad("Supply a profile link or a platform and user ID")
        result = await resolve_link(url, st.downloads.proxy)
        if result["kind"] != "user":
            raise bad("Expected a creator profile link")
        platform, user_id = result["platform"], result["id"]
        token, url = result.get("xsec_token"), result.get("url")
    if not platform or not user_id or len(user_id) > 256 or any(x in user_id for x in ("?", "#", "://", "\\", "..")):
        raise bad("Invalid platform or account ID")
    if not _adapter(request, platform).capability("get_user_posts"):
        raise SocialLensError(ErrorCode.UNSUPPORTED, "This platform does not support creator posts")
    return ok(st.tracker.add(platform, user_id, body.label, url, body.interval_hours, token))


@router.get("")
async def accounts(request: Request):
    """List tracked accounts and each most recent check. Makes no platform requests."""
    return ok(state(request).tracker.accounts())


@router.get("/{account_id}")
async def account_history(request: Request, account_id: int, checks: int = Query(30, ge=1, le=30)):
    """Up to 30 checks, newest first. New means first seen since the initial sample."""
    return ok(state(request).tracker.get(account_id, checks=checks))


@router.patch("/{account_id}")
async def update_account(request: Request, account_id: int, body: AccountEdit):
    """Rename an account or change how often to check it."""
    return ok(state(request).tracker.update(account_id, body.label, body.interval_hours))


@router.post("/{account_id}/check")
async def check_account(request: Request, account_id: int):
    """Read this creator's first page once. Never resume a blocked platform."""
    return ok(await state(request).tracker.check(account_id))


@router.delete("/{account_id}")
async def remove_account(request: Request, account_id: int):
    """Stop tracking and remove its comparison history. Explicit saves remain intact."""
    state(request).tracker.remove(account_id)
    return ok({"id": account_id})
