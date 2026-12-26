"""Thin user-facing CLI for SocialLens (`sociallens <cmd>`).

Running `sociallens` with no arguments starts the backend server (backward compatible).
Subcommands call the local REST API over HTTP (default http://127.0.0.1:17800 or SOCIALLENS_URL),
plus offline/online `doctor` diagnostics and `skill link|unlink|status`.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import stat
import sys
from pathlib import Path
from typing import Any

import httpx

from . import __version__
from .config import REPO_DIR, Settings, get_settings
from .download import ffmpeg_path, resolve_proxy, ytdlp_path

DEFAULT_URL = "http://127.0.0.1:17800"
SKILL_TARGETS = {"agents": ".agents/skills", "claude": ".claude/skills"}


def _base_url(url: str | None) -> str:
    return (url or os.environ.get("SOCIALLENS_URL") or DEFAULT_URL).rstrip("/")


def _api(
    base_url: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    timeout_s: float = 240.0,
) -> tuple[int, dict[str, Any]]:
    query = {k: v for k, v in (params or {}).items() if v is not None}
    try:
        with httpx.Client(base_url=base_url, timeout=timeout_s, trust_env=False) as client:
            res = client.request(method, path, params=query, json=body)
    except httpx.HTTPError as e:
        return 2, {"success": False, "error": {"code": "connection_error", "message": f"cannot reach backend at {base_url}: {e}", "hint": "Start the backend with `sociallens serve` (or `uv run sociallens`)."}}
    try:
        payload = res.json()
    except ValueError:
        return 2, {"success": False, "error": {"code": "bad_response", "message": f"non-JSON HTTP {res.status_code}: {res.text[:200]}"}}
    if not isinstance(payload, dict):
        return 2, {"success": False, "error": {"code": "bad_response", "message": f"unexpected JSON response: {str(payload)[:200]}"}}
    if not payload.get("success"):
        return 1, payload
    return 0, payload


def _emit_md(payload: dict[str, Any]) -> str:
    data = payload.get("data")
    if isinstance(data, dict) and "items" in data and isinstance(data["items"], list):
        lines = []
        for it in data["items"]:
            if not isinstance(it, dict):
                lines.append(f"- {it}")
                continue
            title = it.get("title") or (it.get("content") or "").replace("\n", " ")[:80] or it.get("name") or it.get("id")
            url = it.get("url") or ""
            likes = (it.get("metrics") or {}).get("likes") if isinstance(it.get("metrics"), dict) else it.get("likes")
            meta = f" (likes: {likes})" if likes is not None else ""
            lines.append(f"- [{title}]({url}){meta}" if url else f"- {title}{meta}")
        return "\n".join(lines) if lines else "(empty)"
    if isinstance(data, dict) and "text" in data and "segments" in data:
        header = f"# Transcript ({data.get('platform')}:{data.get('post_id')}, lang={data.get('language')}, source={data.get('source')})\n"
        return header + str(data.get("text") or "")
    if isinstance(data, list):
        lines = []
        for it in data:
            if isinstance(it, dict):
                label = it.get("title") or (it.get("content") or "").replace("\n", " ")[:80] or it.get("name") or it.get("id") or ""
                url = it.get("url") or ""
                likes = (it.get("metrics") or {}).get("likes") if isinstance(it.get("metrics"), dict) else it.get("likes")
                meta = f" (likes: {likes})" if likes is not None else ""
                lines.append(f"- [{label}]({url}){meta}" if url else f"- {label}{meta}")
            else:
                lines.append(f"- {it}")
        return "\n".join(lines) if lines else "(empty)"
    return "```json\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n```"


def _print_result(rc: int, payload: dict[str, Any], fmt: str) -> int:
    if rc != 0:
        if fmt == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            err = payload.get("error") if isinstance(payload.get("error"), dict) else {}
            print(f"error: {err.get('code', 'unknown')}: {err.get('message', '')}", file=sys.stderr)
            if err.get("hint"):
                print(f"hint: {err['hint']}", file=sys.stderr)
        return rc
    if fmt == "md":
        print(_emit_md(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


# ---- skills ------------------------------------------------------------------


def _skill_source_dir() -> Path | None:
    d = REPO_DIR / "skills"
    return d if d.is_dir() else None


def _available_skills(src_root: Path) -> list[Path]:
    return sorted(p for p in src_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def _target_dirs(target: str, home: Path) -> dict[str, Path]:
    keys = list(SKILL_TARGETS) if target == "all" else [target]
    return {k: home / SKILL_TARGETS[k] for k in keys}


def _skill_status(home: Path, target: str = "all") -> dict[str, Any]:
    src_root = _skill_source_dir()
    if src_root is None:
        return {"ok": False, "error": "skills directory not found (available from a source checkout)", "items": []}
    skills = _available_skills(src_root)
    items = []
    for name, tdir in _target_dirs(target, home).items():
        for sp in skills:
            dst = tdir / sp.name
            if dst.is_symlink():
                try:
                    points_to_ours = dst.resolve() == sp.resolve()
                except OSError:
                    points_to_ours = False
                state = "linked" if points_to_ours else "other_symlink"
            elif dst.exists():
                state = "conflict_dir"
            else:
                state = "missing"
            items.append({"target": name, "skill": sp.name, "path": str(dst), "state": state})
    return {"ok": True, "source": str(src_root), "items": items}


def _cmd_skill(action: str, target: str, home: Path, fmt: str) -> int:
    src_root = _skill_source_dir()
    if src_root is None:
        return _print_result(1, {"success": False, "error": {"code": "not_found", "message": "skills directory not found (requires a source checkout)"}}, fmt)
    skills = _available_skills(src_root)
    if action == "status":
        return _print_result(0, {"success": True, "data": _skill_status(home, target)}, fmt)

    results = []
    has_conflict = False
    for name, tdir in _target_dirs(target, home).items():
        if action == "link":
            tdir.mkdir(parents=True, exist_ok=True)
        for sp in skills:
            dst = tdir / sp.name
            if action == "link":
                if dst.is_symlink():
                    try:
                        same = dst.resolve() == sp.resolve()
                    except OSError:
                        same = False
                    if same:
                        results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "unchanged"})
                    else:
                        has_conflict = True
                        results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "conflict_symlink"})
                elif dst.exists():
                    has_conflict = True
                    results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "conflict_exists"})
                else:
                    dst.symlink_to(sp.resolve())
                    results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "linked"})
            elif action == "unlink":
                if dst.is_symlink():
                    try:
                        same = dst.resolve() == sp.resolve()
                    except OSError:
                        same = False
                    if same:
                        dst.unlink()
                        results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "unlinked"})
                    else:
                        results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "skipped_other_symlink"})
                elif dst.exists():
                    results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "skipped_real_dir"})
                else:
                    results.append({"target": name, "skill": sp.name, "path": str(dst), "action": "absent"})
    payload = {"success": not has_conflict, "data": {"results": results}}
    if has_conflict:
        payload["error"] = {"code": "conflict", "message": "refused to overwrite existing non-matching paths"}
    return _print_result(1 if has_conflict else 0, payload, fmt)


# ---- doctor ------------------------------------------------------------------


def run_doctor(base_url: str, settings: Settings | None = None, home: Path | None = None) -> dict[str, Any]:
    s = settings or get_settings()
    h = home or Path.home()
    checks: list[dict[str, Any]] = []

    # 1. Backend connectivity + extension status
    backend_ok = False
    try:
        with httpx.Client(base_url=base_url, timeout=5.0, trust_env=False) as client:
            hr = client.get("/health")
            sr = client.get("/api/v1/status")
        if hr.is_success and sr.is_success:
            backend_ok = True
            st_data = sr.json().get("data") or {}
            checks.append({"name": "backend", "status": "ok", "version": hr.json().get("version"), "url": base_url})
            ext = st_data.get("extension") or {}
            warnings = ext.get("warnings") or []
            diag = st_data.get("diagnosis")
            platforms = st_data.get("platforms") or {}
            logged_in_count = sum(1 for p in platforms.values() if isinstance(p, dict) and p.get("logged_in") is True)
            ext_status = "ok" if ext.get("online") and not warnings and not diag else ("warn" if ext.get("online") else "warn")
            checks.append({
                "name": "extension",
                "status": ext_status,
                "online": bool(ext.get("online")),
                "version": ext.get("extension_version"),
                "logged_in_platforms": logged_in_count,
                "total_platforms": len(platforms),
                "warnings": warnings,
                "diagnosis": diag,
            })
        else:
            checks.append({"name": "backend", "status": "fail", "url": base_url, "http_status": hr.status_code})
    except httpx.HTTPError as e:
        checks.append({"name": "backend", "status": "warn", "url": base_url, "error": str(e), "hint": "Start the backend with `sociallens serve`."})

    # 2. SQLite WAL & FTS5 status
    if s.db_path.exists():
        try:
            conn = sqlite3.connect(f"file:{s.db_path}?mode=ro", uri=True)
            jm = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
            n_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            try:
                n_fts = conn.execute("SELECT COUNT(*) FROM items_fts").fetchone()[0]
            except sqlite3.OperationalError:
                n_fts = None
            conn.close()
            checks.append({
                "name": "sqlite",
                "status": "ok" if jm == "wal" and (n_fts is None or n_fts == n_items) else "warn",
                "path": str(s.db_path),
                "bytes": s.db_path.stat().st_size,
                "journal_mode": jm,
                "items": n_items,
                "items_fts": n_fts,
            })
        except sqlite3.Error as e:
            checks.append({"name": "sqlite", "status": "fail", "path": str(s.db_path), "error": str(e)})
    else:
        checks.append({"name": "sqlite", "status": "ok", "path": str(s.db_path), "exists": False})

    # 3. Token file permissions
    if s.token_path.exists():
        mode = stat.S_IMODE(s.token_path.stat().st_mode)
        ok_perm = (os.name != "posix") or (mode == 0o600)
        checks.append({"name": "token", "status": "ok" if ok_perm else "warn", "path": str(s.token_path), "mode": oct(mode)})
    else:
        checks.append({"name": "token", "status": "ok", "path": str(s.token_path), "exists": False})

    # 4. External media/subtitle tools & proxy
    ff = ffmpeg_path()
    yt = ytdlp_path()
    proxy = resolve_proxy(s.download_proxy)
    checks.append({
        "name": "tools",
        "status": "ok",
        "ffmpeg": ff,
        "yt_dlp": yt,
        "proxy": proxy,
    })

    # 5. Skill links
    sk = _skill_status(h, "all")
    checks.append({
        "name": "skills",
        "status": "ok" if sk.get("ok") else "warn",
        "links": sk.get("items", []),
    })

    has_fail = any(c["status"] == "fail" for c in checks)
    return {"ok": not has_fail, "backend_online": backend_ok, "version": __version__, "checks": checks}


def _render_doctor_human(report: dict[str, Any]) -> str:
    lines = [f"SocialLens Doctor v{report['version']} ({'OK' if report['ok'] else 'ISSUES'})"]
    for c in report["checks"]:
        mark = {"ok": "OK", "warn": "WARN", "fail": "FAIL"}.get(c["status"], c["status"].upper())
        name = c["name"]
        if name == "backend":
            detail = f"{c.get('url')} v{c['version']}" if c["status"] == "ok" else str(c.get("error") or c.get("http_status"))
        elif name == "extension":
            detail = f"online={c['online']} v={c.get('version')} logged_in={c.get('logged_in_platforms')}/{c.get('total_platforms')} warnings={len(c.get('warnings') or [])}"
        elif name == "sqlite":
            detail = f"{c.get('path')} journal={c.get('journal_mode', 'n/a')} items={c.get('items', 0)} fts={c.get('items_fts', 'n/a')}"
        elif name == "token":
            detail = f"{c.get('path')} mode={c.get('mode', 'absent')}"
        elif name == "tools":
            detail = f"ffmpeg={'yes' if c.get('ffmpeg') else 'no'} yt-dlp={'yes' if c.get('yt_dlp') else 'no'} proxy={c.get('proxy') or 'none'}"
        elif name == "skills":
            linked = sum(1 for x in c.get("links") or [] if x.get("state") == "linked")
            detail = f"linked={linked}/{len(c.get('links') or [])}"
        else:
            detail = ""
        lines.append(f"  [{mark}] {name}: {detail}")
    return "\n".join(lines)


# ---- argparse ----------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sociallens", description="SocialLens local social media gateway CLI")
    p.add_argument("--url", default=None, help="Backend URL (default: SOCIALLENS_URL or http://127.0.0.1:17800)")
    p.add_argument("-f", "--format", choices=("json", "md"), default=None, dest="fmt", help="Output format")
    sub = p.add_subparsers(dest="command")

    sv = sub.add_parser("serve", help="Start the local FastAPI backend server")
    sv.add_argument("--host", default=None)
    sv.add_argument("--port", type=int, default=None)

    doc = sub.add_parser("doctor", help="Check backend, extension, SQLite WAL/FTS5, token perms, ffmpeg/yt-dlp, proxy, and skills")
    doc.add_argument("--json", action="store_true", help="Output JSON report")

    sub.add_parser("status", help="Show backend, extension, login, and queue status")
    sub.add_parser("platforms", help="List registered platforms and capabilities")

    res = sub.add_parser("resolve", help="Resolve a post/user link or share short link")
    res.add_argument("link")

    rsm = sub.add_parser("resume", help="Resume a paused platform queue")
    rsm.add_argument("platform")

    srch = sub.add_parser("search", help="Search one platform (or comma-separated platforms)")
    srch.add_argument("platform")
    srch.add_argument("keyword")
    srch.add_argument("--type", choices=("post", "user"), default="post")
    srch.add_argument("--cursor", default=None)
    srch.add_argument("--order", default=None)

    post = sub.add_parser("post", help="Get post detail")
    post.add_argument("platform")
    post.add_argument("post_id")
    post.add_argument("--xsec-token", default=None)

    cm = sub.add_parser("comments", help="Get top-level comments of a post")
    cm.add_argument("platform")
    cm.add_argument("post_id")
    cm.add_argument("--cursor", default=None)
    cm.add_argument("--mode", type=int, default=None)
    cm.add_argument("--xsec-token", default=None)

    dg = sub.add_parser("digest", help="Generate compact comment digest from link or platform+id")
    dg.add_argument("target", help="Post link/short link, or post_id when --platform is given")
    dg.add_argument("--platform", default=None)
    dg.add_argument("--limit", type=int, default=200)
    dg.add_argument("--max-pages", type=int, default=20)
    dg.add_argument("--mode", type=int, default=None)
    dg.add_argument("--xsec-token", default=None)
    dg.add_argument("--no-post", action="store_true")

    tr = sub.add_parser("transcript", help="Fetch video subtitles / transcript")
    tr.add_argument("platform")
    tr.add_argument("post_id")
    tr.add_argument("--lang", default=None)
    tr.add_argument("--cid", default=None)

    ca = sub.add_parser("cache", help="Search local SQLite cache (FTS5 + filters)")
    ca.add_argument("--q", default=None)
    ca.add_argument("--kind", choices=("posts", "users", "comments", "all"), default="posts")
    ca.add_argument("--platform", default=None)
    ca.add_argument("--author", default=None)
    ca.add_argument("--since", default=None)
    ca.add_argument("--until", default=None)
    ca.add_argument("--min-likes", type=int, default=None)
    ca.add_argument("--order", choices=("updated", "published", "likes"), default="updated")
    ca.add_argument("--limit", type=int, default=50)
    ca.add_argument("--offset", type=int, default=0)

    sk = sub.add_parser("skill", help="Manage Agent skill symlinks")
    sk.add_argument("skill_action", choices=("link", "unlink", "status"))
    sk.add_argument("--target", choices=("agents", "claude", "all"), default="all")
    sk.add_argument("--home", default=None, help="Override home directory")
    return p


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        from .main import run

        run()
        return 0

    parser = _build_parser()
    args = parser.parse_args(args_list)
    cmd = args.command
    if cmd is None:
        from .main import run

        run()
        return 0

    fmt = args.fmt or "json"
    base = _base_url(args.url)

    if cmd == "serve":
        import uvicorn

        s = get_settings()
        uvicorn.run("sociallens.asgi:app", host=args.host or s.host, port=args.port or s.port, log_level=s.log_level.lower())
        return 0

    if cmd == "doctor":
        report = run_doctor(base)
        if args.json or args.fmt == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(_render_doctor_human(report))
        return 0 if report["ok"] else 1

    if cmd == "skill":
        return _cmd_skill(args.skill_action, args.target, Path(args.home) if args.home else Path.home(), fmt)

    if cmd == "status":
        rc, payload = _api(base, "GET", "/api/v1/status")
    elif cmd == "platforms":
        rc, payload = _api(base, "GET", "/api/v1/platforms")
    elif cmd == "resolve":
        rc, payload = _api(base, "GET", "/api/v1/resolve", params={"q": args.link})
    elif cmd == "resume":
        rc, payload = _api(base, "POST", f"/api/v1/{args.platform}/resume")
    elif cmd == "search":
        if "," in args.platform:
            rc, payload = _api(base, "GET", "/api/v1/search", params={"keyword": args.keyword, "platforms": args.platform, "type": args.type})
        else:
            rc, payload = _api(base, "GET", f"/api/v1/{args.platform}/search", params={"keyword": args.keyword, "type": args.type, "cursor": args.cursor, "order": args.order})
    elif cmd == "post":
        rc, payload = _api(base, "GET", f"/api/v1/{args.platform}/posts/{args.post_id}", params={"xsec_token": args.xsec_token})
    elif cmd == "comments":
        rc, payload = _api(base, "GET", f"/api/v1/{args.platform}/posts/{args.post_id}/comments", params={"cursor": args.cursor, "mode": args.mode, "xsec_token": args.xsec_token})
    elif cmd == "digest":
        params = {"limit": args.limit, "max_pages": args.max_pages, "mode": args.mode, "include_post": "false" if args.no_post else "true"}
        if args.platform:
            params["xsec_token"] = args.xsec_token
            rc, payload = _api(base, "GET", f"/api/v1/{args.platform}/posts/{args.target}/comments/digest", params=params, timeout_s=360.0)
        else:
            params["url"] = args.target
            rc, payload = _api(base, "GET", "/api/v1/comments/digest", params=params, timeout_s=360.0)
    elif cmd == "transcript":
        rc, payload = _api(base, "GET", f"/api/v1/{args.platform}/posts/{args.post_id}/transcript", params={"lang": args.lang, "cid": args.cid})
    elif cmd == "cache":
        rc, payload = _api(
            base,
            "GET",
            "/api/v1/items",
            params={
                "q": args.q,
                "kind": args.kind,
                "platform": args.platform,
                "author": args.author,
                "since": args.since,
                "until": args.until,
                "min_likes": args.min_likes,
                "order": args.order,
                "limit": args.limit,
                "offset": args.offset,
            },
        )
    else:
        parser.error(f"unknown command: {cmd}")
        return 2

    return _print_result(rc, payload, fmt)


if __name__ == "__main__":
    raise SystemExit(main())
