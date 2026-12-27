"""The developer tool only writes inside a disposable checkout in these tests."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/platforms.py"
spec = importlib.util.spec_from_file_location("platform_setup", SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


@pytest.fixture
def checkout(tmp_path):
    for name in (setup.REGISTRY, setup.CATALOG, setup.SITES, setup.MANIFEST):
        dest = tmp_path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    return tmp_path


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_start_platform_previews_registers_and_never_overwrites(checkout):
    original = snapshot(checkout)
    args = checkout, "sample_board", "样本论坛", "forum.example.org"
    preview = setup.create(*args, dry_run=True)
    assert snapshot(checkout) == original
    assert setup.create(*args) == preview
    saved = snapshot(checkout)
    assert "SampleBoardAdapter()" in saved[setup.REGISTRY].decode()
    assert "sample_board" in saved[setup.CATALOG].decode() and "sample_board" in saved[setup.SITES].decode()
    manifest = json.loads(saved[setup.MANIFEST])
    assert "https://forum.example.org/*" in manifest["host_permissions"]
    for content in manifest["content_scripts"]:
        assert content["matches"].count("https://forum.example.org/*") == 1
    adapter = Path("backend/sociallens/platforms/sample_board/__init__.py")
    assert "internal=True" in saved[adapter].decode()
    compile(saved[adapter], str(adapter), "exec")
    assert Path("docs/platforms/sample_board.md") in saved
    assert Path("backend/tests/test_sample_board_parsers.py") in saved
    with pytest.raises(ValueError):
        setup.create(*args)
    assert snapshot(checkout) == saved


@pytest.mark.parametrize(("slug", "name", "domain"), [
    ("../path", "demo", "sample.org"), ("class", "demo", "sample.org"), ("reddit", "demo", "new.example.org"),
    ("bad_slug", "demo", "a.reddit.com"), ("demo", "demo", "localhost"), ("demo", "demo", "127.0.0.1"),
    ("demo", "demo", "*.example.org"), ("demo", "demo", "x.example.org/path"),
    ("demo", '");alert(1)', "sample.org"), ("demo", "demo", "example.org:8080"),
])
def test_invalid_platform_does_not_change_files(checkout, slug, name, domain):
    before = snapshot(checkout)
    with pytest.raises(ValueError):
        setup.create(checkout, slug, name, domain)
    assert snapshot(checkout) == before


def test_incomplete_registry_fails_without_partial_writes(checkout):
    (checkout / setup.CATALOG).write_text("unknown format", encoding="utf-8")
    before = snapshot(checkout)
    with pytest.raises(ValueError):
        setup.create(checkout, "demo", "demo", "example.org")
    assert snapshot(checkout) == before


def test_never_shadows_an_existing_module(checkout):
    (checkout / setup.REGISTRY.parent / "legacy.py").write_text("# existing", encoding="utf-8")
    before = snapshot(checkout)
    with pytest.raises(ValueError):
        setup.create(checkout, "legacy", "demo", "example.org")
    assert snapshot(checkout) == before


def test_contract_detects_missing_actions_hosts_and_permissions():
    site = {"id": "demo", "hosts": ["example.org"], "matches": ["https://example.org/*"]}
    page = {"id": "demo", "hosts": ["example.org"], "actions": ["get_post"]}
    rules = {"host_permissions": site["matches"], "content_scripts": [{"matches": site["matches"]}]}
    expected = {"demo": ["get_post"]}
    assert setup.mismatches(expected, [site], [page], rules) == []
    page.update(hosts=["other.org"], actions=[])
    rules["content_scripts"][0]["matches"] = []
    errors = setup.mismatches(expected, [site], [page], rules)
    assert any("get_post" in error for error in errors)
    assert any("hosts" in error for error in errors)
    assert any("matches" in error for error in errors)
