"""Endpoints reserved for the extension (not currently called by the extension build).
All require the shared token header."""

from __future__ import annotations

import re

from fastapi import APIRouter, Header, Request

from ..logging_setup import get_logger
from ..models.errors import ErrorCode, SocialLensError
from .deps import ok, state

router = APIRouter(prefix="/internal", tags=["internal"])
log = get_logger("api.internal")

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")


def _check_token(request: Request, token: str | None) -> None:
    if token != state(request).token:
        raise SocialLensError(ErrorCode.BAD_REQUEST, "invalid token")


def _safe_segment(value: str, label: str) -> str:
    if not _SAFE_SEGMENT.fullmatch(value) or value in (".", ".."):
        raise SocialLensError(ErrorCode.BAD_REQUEST, f"invalid {label}")
    return value


@router.post("/upload")
async def upload(
    request: Request,
    x_sociallens_token: str | None = Header(default=None),
    x_task_id: str | None = Header(default=None),
    x_seq: int = Header(default=0),
    x_filename: str | None = Header(default=None),
):
    """Reserved for large payloads (>1 MB) and download chunks; currently unused by the extension."""
    _check_token(request, x_sociallens_token)
    if not x_task_id:
        raise SocialLensError(ErrorCode.BAD_REQUEST, "X-Task-Id header required")
    st = state(request)
    uploads_root = st.settings.uploads_dir.resolve()
    task_id = _safe_segment(x_task_id, "X-Task-Id")
    name = _safe_segment(x_filename, "X-Filename") if x_filename is not None else f"{x_seq:06d}.bin"
    task_dir = uploads_root / task_id
    path = (task_dir / name).resolve()
    if not path.is_relative_to(uploads_root):
        raise SocialLensError(ErrorCode.BAD_REQUEST, "invalid upload path")
    body = await request.body()
    task_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    log.info("upload stored", task_id=task_id, seq=x_seq, bytes=len(body))
    return ok({"path": str(path), "bytes": len(body)})
