"""Redacted structural traces saved on parse errors and broken health probes.

Only shapes and lengths are written — never raw text, names, tokens, cookies or query strings —
so traces can be inspected safely when a site changes its response layout.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_SENSITIVE_KEY = re.compile(r"(cookie|token|authorization|auth_|_auth|^auth$|secret|session|password|csrf|signature)", re.I)


def strip_url_query(url: str) -> str:
    """Drop query string and fragment, leaving scheme://host/path."""
    try:
        parts = urlsplit(url)
        if not parts.scheme and not parts.netloc:
            return url.split("?", 1)[0].split("#", 1)[0]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    except ValueError:
        return "<invalid-url>"


def skeleton(obj: Any, max_depth: int = 6, max_keys: int = 40) -> Any:
    """Return a JSON-serializable structural skeleton with all content redacted."""
    if obj is None or isinstance(obj, bool):
        return obj
    if isinstance(obj, (int, float)):
        return type(obj).__name__
    if isinstance(obj, str):
        if obj.startswith(("http://", "https://")):
            return f"url({strip_url_query(obj)}, len={len(obj)})"
        return f"str(len={len(obj)})"
    if max_depth <= 0:
        return f"<{type(obj).__name__}>"
    if isinstance(obj, list):
        return {
            "_type": "list",
            "len": len(obj),
            "sample": skeleton(obj[0], max_depth - 1, max_keys) if obj else None,
        }
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        keys = list(obj.keys())
        for k in keys[:max_keys]:
            ks = str(k)
            if _SENSITIVE_KEY.search(ks):
                out[ks] = "<redacted>"
            else:
                out[ks] = skeleton(obj[k], max_depth - 1, max_keys)
        if len(keys) > max_keys:
            out["_truncated_keys"] = len(keys) - max_keys
        return out
    return f"<{type(obj).__name__}>"


def _safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(s)).strip("_") or "unknown"


class TraceStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def save(
        self,
        platform: str,
        action: str,
        source: str,
        *,
        task_id: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        raw: Any = None,
    ) -> Path:
        pdir = self.root / _safe_name(platform)
        pdir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y-%m-%d")
        suffix = _safe_name(task_id) if task_id else str(int(time.time() * 1000))
        path = pdir / f"{stamp}_{_safe_name(action)}_{suffix}.json"
        doc = {
            "at": now.isoformat(timespec="seconds"),
            "platform": platform,
            "action": action,
            "source": source,
            "task_id": task_id,
            "error_code": error_code,
            "error_message": (error_message or "")[:300] or None,
            "shape": skeleton(raw) if raw is not None else None,
        }
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def list_recent(self, platform: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if not self.root.exists():
            return []
        roots = [self.root / _safe_name(platform)] if platform else [p for p in self.root.iterdir() if p.is_dir()]
        files: list[Path] = []
        for r in roots:
            if r.exists():
                files.extend(r.glob("*.json"))
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        out: list[dict[str, Any]] = []
        for f in files[:limit]:
            try:
                out.append({**json.loads(f.read_text(encoding="utf-8")), "file": str(f.relative_to(self.root))})
            except (OSError, ValueError):
                pass
        return out
