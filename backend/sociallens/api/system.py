from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request

from .. import __version__, updates
from ..config import BACKEND_DIR, REPO_DIR
from ..models.errors import ErrorCode, SocialLensError
from .deps import ok, state

router = APIRouter(tags=["system"])
EXTENSION_ZIP = Path(__file__).resolve().parents[1] / "ui" / f"sociallens-extension-v{__version__}.zip"
SOURCE_CHECKOUT = (BACKEND_DIR / "pyproject.toml").is_file() and (REPO_DIR / "extension").is_dir()


@router.post("/updates/check")
def check_for_updates():
    """Read metadata about the latest stable release. Installation is restricted to the local CLI."""
    try:
        return ok(updates.check())
    except updates.UpdateError as exc:
        raise SocialLensError(ErrorCode.UPDATE_UNAVAILABLE, str(exc)) from exc


@router.get("/status")
async def status(request: Request):
    """Backend version, extension connections, per-platform login state and open tabs, queue state (pending, paused, page-load budget use)."""
    st = state(request)
    platforms = {}
    tabs = st.hub.tab_states
    for adapter in st.registry.all():
        tab = tabs.get(adapter.id)
        platforms[adapter.id] = {
            "name": adapter.name,
            "logged_in": None if tab is None else tab["logged_in"],
            "login_required": None if tab is None else tab.get("login_required", True),
            "tabs": [] if tab is None else tab["tab_ids"],
            "recording": adapter.id in st.hub.recording,
            "login_url": adapter.login_url or adapter.home_url,
            "login_hint": adapter.login_hint,
        }
    return ok(
        {
            "backend_version": __version__,
            "source_checkout": SOURCE_CHECKOUT,
            "extension": {
                **st.hub.status(),
                "download_url": f"/ui/{EXTENSION_ZIP.name}" if EXTENSION_ZIP.is_file() else None,
            },
            "platforms": platforms,
            "queues": st.tasks.status(),
            "diagnosis": st.tasks.diagnosis(),
        }
    )
