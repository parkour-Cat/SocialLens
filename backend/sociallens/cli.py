"""Thin user-facing CLI for SocialLens (`sociallens <cmd>`).

Running `sociallens` with no arguments starts the backend server (backward compatible).
Subcommands call the local REST API over HTTP (default http://127.0.0.1:17800 or SOCIALLENS_URL),
plus offline/online `doctor` diagnostics and `skill list|demo|link|unlink|status`.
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

from . import __version__, skill_catalog, skill_install
from .config import Settings, get_settings
from .digest import DIGEST_WAIT_S, mask_digest_authors
from .download import ffmpeg_path, resolve_proxy, ytdlp_path

DEFAULT_URL = "http://127.0.0.1:17800"
SKILL_TARGETS = ("agents", "codex", "claude", "openclaw")


def _base_url(url: str | None) -> str:
    return (url or os.environ.get("SOCIALLENS_URL") or DEFAULT_URL).rstrip("/")


def _load_digest(path: Path) -> dict:
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("Digest exceeds 4 MB")
    digest = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(digest, dict):
        raise ValueError("Expected a digest object")
    return digest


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
                label = it.get("title") or (it.get("content") or "").replace("\n", " ")[:80] or it.get("name") or it.get("label") or it.get("id") or ""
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
    return skill_catalog.source_dir()


def _missing_skills(fmt: str) -> int:
    return _print_result(1, {"success": False, "error": {
        "code": "skills_missing", "message": "Bundled skills are missing or incomplete. Reinstall a matching release.",
    }}, fmt)


def _available_skills(src_root: Path) -> list[Path]:
    try:
        return [src_root / e["name"] for e in skill_catalog.catalog(src_root).values()]
    except (ValueError, OSError):
        return []


def _destinations(target: str | None, home: Path | None, name: str) -> dict[str, Path]:
    if target is not None and target != "all":
        return {target: skill_install.destination(target, name, home)}
    # Shared and Codex skills can be found by the same client. Avoid creating duplicates.
    shared = skill_install.destination("agents", name, home)
    codex = skill_install.destination("codex", name, home)
    paths = {"codex": codex} if codex != shared and os.path.lexists(codex) else {"agents": shared}
    paths["claude"] = skill_install.destination("claude", name, home)
    if target == "all":
        paths["openclaw"] = skill_install.destination("openclaw", name, home)
    return paths


def _skill_status(home: Path | None, target: str | None = "all") -> dict[str, Any]:
    src_root = _skill_source_dir()
    skills = _available_skills(src_root) if src_root else []
    if not skills:
        return {"ok": False, "error": "Missing or incomplete bundled skills", "items": []}
    items = []
    for sp in skills:
        for name, dst in _destinations(target, home, sp.name).items():
            state = skill_install.state(sp, dst)
            items.append({"target": name, "skill": sp.name, "path": str(dst), "state": state})
    return {"ok": True, "source": str(src_root), "items": items}


def _cmd_skill(action: str, target: str | None, home: Path | None, fmt: str, *, copy: bool = False) -> int:
    src_root = _skill_source_dir()
    skills = _available_skills(src_root) if src_root else []
    if not src_root or not skills:
        return _missing_skills(fmt)
    if action == "status":
        return _print_result(0, {"success": True, "data": _skill_status(home, target)}, fmt)

    results = []
    copy = copy or src_root.name == "_skills"
    for sp in skills:
        for name, dst in _destinations(target, home, sp.name).items():
            row = {"target": name, "skill": sp.name, "path": str(dst)}
            try:
                result = skill_install.install(sp, dst, copy=copy, refresh=True) if action == "link" else skill_install.uninstall(sp, dst)
            except (OSError, ValueError) as exc:
                result = "failed"
                row["reason"] = str(exc)
            results.append({**row, "action": result})
    failed = any(r["action"] == "failed" for r in results)
    conflict = any(r["action"].startswith("conflict_") for r in results)
    payload = {"success": not (failed or conflict), "data": {"results": results}}
    if failed:
        payload["error"] = {"code": "install_error", "message": "Could not update one or more skills. See results."}
    elif conflict:
        payload["error"] = {"code": "conflict", "message": "Existing or modified files were preserved. Check skill status before relinking."}
    return _print_result(int(failed or conflict), payload, fmt)


# ---- doctor ------------------------------------------------------------------


def run_doctor(base_url: str, settings: Settings | None = None, home: Path | None = None) -> dict[str, Any]:
    s = settings or get_settings()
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
                "download_url": ext.get("download_url"),
                "diagnosis": diag,
            })
        else:
            checks.append({"name": "backend", "status": "fail", "url": base_url, "http_status": hr.status_code})
    except httpx.HTTPError as e:
        checks.append({"name": "backend", "status": "warn", "url": base_url, "error": str(e), "hint": "Start the backend with `sociallens serve`."})

    if backend_ok:
        rc, actions = _api(base_url, "GET", "/api/v1/health/actions", timeout_s=5)
        if not rc:
            counts = actions["data"]["summary"]
            checks.append({
                "name": "actions", "status": "warn" if counts["ok"] < counts["total"] else "ok",
                "summary": counts, "guide": f"{base_url.rstrip('/')}/ui/#/setup",
            })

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
    sk = _skill_status(home, "all")
    checks.append({
        "name": "skills",
        "status": "ok" if sk.get("ok") else "warn",
        "links": sk.get("items", []),
    })

    has_fail = any(c["status"] == "fail" for c in checks)
    return {"ok": not has_fail, "backend_online": backend_ok, "base_url": base_url.rstrip("/"), "version": __version__, "checks": checks}


def _render_doctor_human(report: dict[str, Any]) -> str:
    lines = [f"SocialLens Doctor v{report['version']} ({'OK' if report['ok'] else 'ISSUES'})"]
    for c in report["checks"]:
        mark = {"ok": "OK", "warn": "WARN", "fail": "FAIL"}.get(c["status"], c["status"].upper())
        name = c["name"]
        if name == "backend":
            detail = f"{c.get('url')} v{c['version']}" if c["status"] == "ok" else str(c.get("error") or c.get("http_status"))
        elif name == "extension":
            detail = f"online={c['online']} v={c.get('version')} logged_in={c.get('logged_in_platforms')}/{c.get('total_platforms')} warnings={len(c.get('warnings') or [])}"
        elif name == "actions":
            counts = c["summary"]
            detail = " ".join(f"{key}={count}" for key, count in counts.items()) + f"  {c['guide']}"
        elif name == "sqlite":
            detail = f"{c.get('path')} journal={c.get('journal_mode', 'n/a')} items={c.get('items', 0)} fts={c.get('items_fts', 'n/a')}"
        elif name == "token":
            detail = f"{c.get('path')} mode={c.get('mode', 'absent')}"
        elif name == "tools":
            detail = f"ffmpeg={'yes' if c.get('ffmpeg') else 'no'} yt-dlp={'yes' if c.get('yt_dlp') else 'no'} proxy={c.get('proxy') or 'none'}"
        elif name == "skills":
            linked = sum(1 for x in c.get("links") or [] if x.get("state") in {"linked", "copied"})
            detail = f"installed={linked}/{len(c.get('links') or [])}"
        else:
            detail = ""
        lines.append(f"  [{mark}] {name}: {detail}")
        if name == "extension":
            for warning in c["warnings"]:
                lines.append(f"    {warning.get('hint', warning.get('code'))}")
            if c["status"] != "ok" and c.get("download_url"):
                lines.append(f"    Matching extension: {report['base_url']}{c['download_url']}")
    return "\n".join(lines)


# ---- argparse ----------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sociallens", description="SocialLens local social media gateway CLI")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--url", default=None, help="Backend URL (default: SOCIALLENS_URL or http://127.0.0.1:17800)")
    p.add_argument("-f", "--format", choices=("json", "md"), default=None, dest="fmt", help="Output format")
    sub = p.add_subparsers(dest="command")

    sv = sub.add_parser("serve", help="Start the local FastAPI backend server")
    sv.add_argument("--host", default=None)
    sv.add_argument("--port", type=int, default=None)

    from .agent_service import DEFAULT_PORT, port_number

    agent = sub.add_parser("agent", help="Set up Agent tools and manage the local service")
    actions = agent.add_subparsers(dest="agent_action", required=True)
    for action, help_text in (
        ("start", "Start or reuse this version on 127.0.0.1"),
        ("stop", "Ask an idle Agent-managed service to stop"),
        ("setup", "Configure the chosen Agent, install skills and start the service"),
        ("check", "Report local service, browser, sign-in and optional Agent configuration"),
    ):
        command = actions.add_parser(action, help=help_text)
        command.add_argument("--port", type=port_number, default=DEFAULT_PORT)
        command.add_argument("--json", action="store_true", help="JSON output (default)")
        if action in ("setup", "check"):
            command.add_argument("--client", choices=("codex", "claude", "openclaw", "other"), required=action == "setup")
        if action == "setup":
            command.add_argument("--start-on-connect", action="store_true", help="Start when MCP connects instead of on first tool use")

    desktop = sub.add_parser("desktop", help="Start or reuse the local server and open the setup guide")
    desktop.add_argument("--auto-update", action="store_true", help="Check and install a stable desktop release before starting")
    update = sub.add_parser("update", help="Check for a stable desktop release without changing the current installation")
    change = update.add_mutually_exclusive_group()
    change.add_argument("--apply", action="store_true", help="Install into an isolated directory for the next desktop launch")
    change.add_argument("--rollback", action="store_true", help="Use the previous desktop version on the next launch")

    doc = sub.add_parser("doctor", help="Check backend, extension, SQLite WAL/FTS5, token perms, ffmpeg/yt-dlp, proxy, and skills")
    doc.add_argument("--json", action="store_true", help="Output JSON report")

    sub.add_parser("status", help="Show backend, extension, login, and queue status")
    checks = sub.add_parser("checks", help="List local action results or verify a post with fresh reads")
    selection = checks.add_mutually_exclusive_group()
    selection.add_argument("--platform", help="Show only this platform")
    selection.add_argument("--verify", metavar="URL", help="Read this post and its comments, including one continuation")
    checks.add_argument("--keyword", default="", help="Also check keyword search with --verify")
    checks.add_argument("--no-next", action="store_true", help="Skip the second page of comments with --verify")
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
    srch.add_argument("-f", "--format", choices=("json", "md"), dest="fmt", default=argparse.SUPPRESS)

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
    dg.add_argument("--hide-authors", action="store_true", help="Clear display names in the preview. Text and URLs stay visible.")

    report = sub.add_parser("report", help="Analyze a post link or a saved comment digest")
    source = report.add_mutually_exclusive_group(required=True)
    source.add_argument("link", nargs="?", help="Full post link, short link or BV id")
    source.add_argument("--digest", type=Path, help="Read a SocialLens digest JSON file instead of opening a site")
    topics = sub.add_parser("topics", help="Compare comments on the same topic across platforms")
    topics.add_argument("keyword")
    sites = topics.add_mutually_exclusive_group()
    sites.add_argument("--platforms", help="Up to four comma-separated site ids")
    sites.add_argument("--digests", nargs="+", type=Path, help="Compare 2–12 different saved digests offline")
    topics.add_argument("--posts-per-platform", type=int, choices=(1, 2, 3), default=1)
    for command, limit, pages in ((report, 200, 20), (topics, 40, 2)):
        command.add_argument("--limit", type=int, default=limit, help="Max comments per post")
        command.add_argument("--max-pages", type=int, default=pages)
        command.add_argument("--focus", action="append", default=[], help="Optional focus term, repeat up to 8 times")

    library = sub.add_parser("library", help="Search explicit saves or read one saved item")
    library.add_argument("--id", type=int, help="Read one item by its library id")
    for field in ("q", "kind", "tag", "platform"):
        library.add_argument("--" + field)
    library.add_argument("--limit", type=int, default=20)
    library.add_argument("--offset", type=int, default=0)
    tracking = sub.add_parser("tracking", help="Read tracked accounts or their history without requesting a check")
    tracking.add_argument("--id", type=int, help="Tracked account id")
    tracking.add_argument("--checks", type=int, default=3, help="Most recent checks, up to 30")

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

    sk = sub.add_parser("skill", help="Manage agent skills")
    sk.add_argument("skill_action", choices=("list", "demo", "link", "unlink", "status"))
    sk.add_argument("skill_name", nargs="?", help="Bundled skill name for demo")
    sk.add_argument("--lang", choices=("zh", "en"), default="zh", help="Language of the task or prompts")
    sk.add_argument("--target", choices=(*SKILL_TARGETS, "all"), help="Default: agents and claude")
    sk.add_argument("--copy", action="store_true", help="Install a managed copy instead of a symlink")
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

    if cmd == "agent":
        from .agent import run_agent

        if args.url is not None:
            parser.error("agent uses 127.0.0.1 only. Use --port to choose the local port.")
        source = _skill_source_dir() if getattr(args, "client", None) else None
        report = run_agent(args.agent_action, args.port, getattr(args, "client", None),
                           _available_skills(source) if source else [], getattr(args, "start_on_connect", False))
        return _print_result(int(not report["success"]), report, fmt)

    if cmd == "desktop":
        from .desktop import launch

        return launch(get_settings(), args.auto_update)

    if cmd == "update":
        from . import updates

        try:
            home = updates.root()
            data = {"selected": updates.rollback(home)} if args.rollback else updates.check(home, apply=args.apply)
            return _print_result(0, {"success": True, "data": data}, fmt)
        except (updates.UpdateError, OSError) as exc:
            return _print_result(1, {"success": False, "error": {"code": "update_failed", "message": str(exc)}}, fmt)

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
        if args.skill_action in ("list", "demo"):
            try:
                if (args.skill_action == "demo") != bool(args.skill_name):
                    raise skill_catalog.InvalidSkill("A skill name is required only for demo")
                data = skill_catalog.example(args.skill_name, args.lang)
            except skill_catalog.InvalidSkill:
                return _print_result(1, {"success": False, "error": {
                    "code": "invalid_skill", "message": "Use skill list, then skill demo <name> from that list.",
                }}, fmt)
            except (OSError, ValueError):
                return _missing_skills(fmt)
            return _print_result(0, {"success": True, "data": data}, fmt)
        if args.skill_name is not None:
            return _print_result(1, {"success": False, "error": {
                "code": "invalid_skill", "message": "Only skill demo accepts a skill name.",
            }}, fmt)
        return _cmd_skill(args.skill_action, args.target, Path(args.home) if args.home else None, fmt, copy=args.copy)

    if cmd == "checks":
        if args.verify:
            rc, payload = _api(base, "POST", "/api/v1/health/verify", timeout_s=420,
                               body={"url": args.verify, "keyword": args.keyword, "check_next": not args.no_next})
            if not rc:
                _print_result(rc, payload, fmt)
                return int(any(r["state"] != "ok" for r in payload["data"]["checks"]))
        else:
            if args.keyword or args.no_next:
                parser.error("--keyword and --no-next require --verify")
            rc, payload = _api(base, "GET", "/api/v1/health/actions", params={"platform": args.platform})
    elif cmd == "status":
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
            rc, payload = _api(base, "GET", f"/api/v1/{args.platform}/posts/{args.target}/comments/digest", params=params, timeout_s=DIGEST_WAIT_S + 240.0)
        else:
            params["url"] = args.target
            rc, payload = _api(base, "GET", "/api/v1/comments/digest", params=params, timeout_s=DIGEST_WAIT_S + 240.0)
        if args.hide_authors and rc == 0:
            mask_digest_authors(payload.get("data"))
    elif cmd in ("report", "topics"):
        route = cmd
        body = {"focus": args.focus}
        if cmd == "topics":
            body["keyword"] = args.keyword
        try:
            if cmd == "report" and args.digest:
                body["digest"] = _load_digest(args.digest)
            elif cmd == "topics" and args.digests:
                if not 2 <= len(args.digests) <= 12:
                    raise ValueError("Expected 2–12 different posts")
                route = "compare"
                body["digests"] = [_load_digest(path) for path in args.digests]
            else:
                body.update(limit=args.limit, max_pages=args.max_pages)
                if cmd == "report":
                    body["url"] = args.link
                else:
                    body["posts_per_platform"] = args.posts_per_platform
                    if args.platforms:
                        body["platforms"] = [s.strip() for s in args.platforms.split(",")]
        except (OSError, ValueError) as e:
            return _print_result(1, {"success": False, "error": {"code": "bad_request", "message": str(e)}}, fmt)
        timeout = 240.0 + DIGEST_WAIT_S * body.get("posts_per_platform", 1)
        rc, payload = _api(base, "POST", f"/api/v1/research/{route}", body=body, timeout_s=timeout)
    elif cmd == "library":
        if args.id is not None:
            rc, payload = _api(base, "GET", f"/api/v1/library/{args.id}")
        else:
            keys = ("q", "kind", "tag", "platform", "limit", "offset")
            rc, payload = _api(base, "GET", "/api/v1/library", params={key: getattr(args, key) for key in keys})
    elif cmd == "tracking":
        if args.id is not None:
            rc, payload = _api(base, "GET", f"/api/v1/tracking/{args.id}", params={"checks": args.checks})
        else:
            rc, payload = _api(base, "GET", "/api/v1/tracking")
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
