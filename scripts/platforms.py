"""Create a reviewed, source-level adapter or check backend/extension agreement."""
from __future__ import annotations

import argparse
import json
import keyword
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path("backend/sociallens/platforms/registry.py")
SITES = Path("extension/src/platforms/index.ts")
CATALOG = Path("extension/src/page/platforms/catalog.ts")
MANIFEST = Path("extension/manifest.json")


def _templates(slug, symbol, name, host):
    url = f"https://{host}/"
    return {
        Path(f"backend/sociallens/platforms/{slug}/__init__.py"): f'''"""Draft adapter. Expose reads only after a scrubbed sample passes the parser tests."""

from ..base import Capability, PlatformAdapter, RateLimit
from .parsers import parse_probe


class {symbol}Adapter(PlatformAdapter):
    id = "{slug}"
    name = "{name}"
    home_url = login_url = "{url}"
    domains = ("{host}",)
    rate_limit = RateLimit(interval_s=5.0, jitter_s=2.0, page_loads=10)
    capabilities = {{
        "probe": Capability("probe", "call", "Document readiness only", internal=True),
    }}

    def parse(self, action, raw):
        return parse_probe(raw) if action == "probe" else super().parse(action, raw)
''',
        Path(f"backend/sociallens/platforms/{slug}/parsers.py"): '''def parse_probe(raw):
    ready = raw.get("ready") if isinstance(raw, dict) else None
    if ready not in ("loading", "interactive", "complete"):
        raise ValueError("Missing document readiness")
    return {"ready": ready}
''',
        Path(f"extension/src/platforms/{slug}/index.ts"): f'''import type {{ PlatformDef }} from "../types";

export const site{symbol}: PlatformDef = {{
  id: "{slug}",
  name: "{name}",
  homeUrl: "{url}",
  hosts: ["{host}"],
  matches: ["{url}*"],
  loginUrl: "{url}",
  loginHint: "在浏览器中打开{name}",
  loginRequired: false, // Revisit before exposing a public action.
}};
''',
        Path(f"extension/src/page/platforms/{slug}.ts"): f'''import type {{ PagePlatform }} from "./types";

export const site{symbol}Page: PagePlatform = {{
  id: "{slug}",
  hosts: ["{host}"],
  actions: {{ probe: async () => ({{ ready: document.readyState }}) }},
}};
''',
        Path(f"backend/tests/test_{slug}_parsers.py"): f'''import pytest

from sociallens.platforms.registry import build_registry


def test_{slug}_probe():
    adapter = build_registry().get("{slug}")
    assert adapter.capability("probe").internal
    assert adapter.parse("probe", {{"ready": "complete", "ignored": 1}}) == {{"ready": "complete"}}
    with pytest.raises(ValueError):
        adapter.parse("probe", {{}})
''',
        Path(f"docs/platforms/{slug}.md"): f"""# {name}

当前只检查 {host} 的页面是否就绪，尚未验证公开功能。

- [ ] 确认登录条件、精确域名、访问频率和平台使用规则。
- [ ] 在本地完成解析，提交经过审查的脱敏样本和测试。原始录制留在本机。
- [ ] 添加对应的页面动作、后端声明和链接识别规则。运行 `scripts/platforms.py check`。
- [ ] 在控制台分别验证详情、评论文字和新一页记录，再更新本文档。
""",
    }


def _register(source: str, statement: str, entry: str, prefix: str) -> str:
    for marker, line in (("imports", statement), ("sites", entry)):
        tag = f"{prefix} scaffold:{marker}"
        markers = [s for s in source.splitlines() if s.strip() == tag]
        if len(markers) != 1:
            raise ValueError(f"Missing or ambiguous marker {tag}")
        source = source.replace(tag, f"{line}\n{markers[0]}")
    return source


def create(root: Path, slug: str, name: str, host: str, *, dry_run=False) -> list[str]:
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", slug) or len(slug) > 40 or keyword.iskeyword(slug):
        raise ValueError("Use a short lowercase identifier, e.g. sample_board")
    if not re.fullmatch(r"[\w .-]{1,48}", name) or not name.strip() or name != name.strip():
        raise ValueError("Use a plain display name")
    if len(host) > 253 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
        raise ValueError("Use one exact DNS hostname, without scheme, wildcard or port")
    symbol = "".join(part.capitalize() for part in slug.split("_"))
    files = _templates(slug, symbol, name, host)
    if (any((root / p).exists() for p in files)
            or any((root / d / f"{slug}{ext}").exists() for d, ext in ((REGISTRY.parent, ".py"), (SITES.parent, ".ts")))):
        raise ValueError("Refusing to overwrite existing adapter files")
    sources = {p: (root / p).read_text(encoding="utf-8") for p in (REGISTRY, SITES, CATALOG, MANIFEST)}
    if (f"from .{slug} import " in sources[REGISTRY] or f"{symbol}Adapter(" in sources[REGISTRY]
            or any(f'from "./{slug}"' in sources[p] for p in (SITES, CATALOG))):
        raise ValueError("Platform is already registered")
    manifest = json.loads(sources[MANIFEST])
    for match in manifest["host_permissions"]:
        scope = match.split("/")[2]
        if host == scope or (scope.startswith("*.") and (host == scope[2:] or host.endswith(scope[1:]))):
            raise ValueError("Host already covered by the manifest")
    pattern = f"https://{host}/*"
    manifest["host_permissions"].append(pattern)
    for block in manifest["content_scripts"]:
        block["matches"].append(pattern)
    files[MANIFEST] = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    files[REGISTRY] = _register(sources[REGISTRY], f"from .{slug} import {symbol}Adapter", f"{symbol}Adapter(),", "#")
    for file, suffix in ((SITES, ""), (CATALOG, "Page")):
        key = f"site{symbol}{suffix}"
        files[file] = _register(sources[file], f'import {{ {key} }} from "./{slug}";', f"{key},", "//")
    if any(not (root / p).resolve().is_relative_to(root.resolve()) for p in files):
        raise ValueError("Output outside checkout")
    if not dry_run:
        for path, text in files.items():
            dest = root / path
            dest.parent.mkdir(exist_ok=True, parents=True)
            with dest.open("w" if path in sources else "x", encoding="utf-8", newline="\n") as output:
                output.write(text)
    return sorted(p.as_posix() for p in files)


def mismatches(expected: dict, sites: list, pages: list, manifest: dict) -> list[str]:
    errors = []
    for side, rows in (("sites", sites), ("pages", pages)):
        ids = {r["id"] for r in rows}
        if len(ids) != len(rows) or ids != set(expected):
            errors.append(f"{side} registry has duplicates or missing platforms {sorted(ids ^ set(expected))}")
    by_id = {p["id"]: p for p in pages}
    all_matches = set()
    for site in sites:
        key = site["id"]
        page = by_id.get(key, {})
        if set(site["hosts"]) != set(page.get("hosts", [])):
            errors.append(f"{key} hosts disagree")
        diff = set(expected.get(key, [])) ^ set(page.get("actions", []))
        if diff:
            errors.append(f"{key} action differences {sorted(diff)}")
        matches = {"https://" + ("*" if h.startswith(".") else "") + h + "/*" for h in site["hosts"]}
        if matches != set(site["matches"]) or matches & all_matches:
            errors.append(f"{key} URL matches disagree or overlap")
        all_matches.update(matches)
    if set(manifest["host_permissions"]) - {"http://127.0.0.1:*/*"} != all_matches:
        errors.append("manifest host_permissions disagree")
    if not manifest["content_scripts"] or any(set(c["matches"]) != all_matches for c in manifest["content_scripts"]):
        errors.append("manifest content script matches disagree")
    return errors


def check(root):
    sys.path.insert(0, str(root / "backend"))
    from sociallens.platforms.registry import build_registry

    expected = {
        a.id: [name for name, c in a.capabilities.items()
               if name != "echo" and (c.strategy != "backend" or c.fallback_strategy)]
        for a in build_registry().all()
    }
    data = json.loads(subprocess.check_output(["node", str(root / "extension/inspect-platforms.mjs")]))
    errors = mismatches(expected, data["sites"], data["pages"], json.loads((root / MANIFEST).read_text(encoding="utf-8")))
    if errors:
        raise ValueError("\n".join(errors))
    print(f"Checked {len(expected)} platforms, {sum(map(len, expected.values()))} page actions and website permissions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new")
    new.add_argument("slug")
    new.add_argument("--name", required=True)
    new.add_argument("--host", required=True)
    new.add_argument("--dry-run", action="store_true")
    commands.add_parser("check")
    args = parser.parse_args()
    try:
        if args.command == "check":
            check(ROOT)
        else:
            print("\n".join(create(ROOT, args.slug, args.name, args.host, dry_run=args.dry_run)))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
