"""Test the built extension and Agent CLI in a fresh, offline Chromium profile.

    uv run --project backend --extra dev --frozen python scripts/e2e_onboarding.py
    # Optionally pass --extension <unpacked> --python <installed Python> --screenshots <dir>
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from e2e_research import isolated_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import expect, sync_playwright
from sociallens import __version__, agent_service, skill_catalog

DEFAULT_EXTENSION = Path(__file__).resolve().parents[1] / "extension/dist"
SECRET = "test-credential-must-not-be-copied"


def run_cli(python, env, port, action):
    result = subprocess.run(
        [str(python), "-I", "-m", "sociallens.cli", "agent", action, "--port", str(port)],
        env=env, capture_output=True, encoding="utf-8", timeout=45, check=False,
    )
    report = json.loads(result.stdout)
    assert result.returncode == 0, (action, report.get("error", {}).get("code"))
    return report["data"]["server"]


async def tools(python, env, port):
    params = StdioServerParameters(command=str(python), args=[
        "-I", "-m", "sociallens.mcp", "--start-backend", "--port", str(port)
    ], env=env)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        status = await session.call_tool("status", {})
        assert status.structured_content["data"]["extension"]["online"]
        result = await session.call_tool("list_platforms", {})
        sites = {item["id"]: item for item in result.structured_content["data"]}
        assert sites["youtube"]["login_required"] is False
        assert sites["xiaohongshu"]["login_required"] is True
        listing = await session.call_tool("get_skill_example", {})
        assert listing.structured_content["data"] == skill_catalog.example()
        for entry in listing.structured_content["data"]["skills"]:
            example = await session.call_tool("get_skill_example", {"skill": entry["name"]})
            assert example.structured_content["data"] == skill_catalog.example(entry["name"])


def exercise(ctx, worker, home, args, port):
    def connect(target):
        worker.evaluate("""async cfg => {
          await chrome.storage.local.set(cfg);
          await self.__sociallens.reconnect();
        }""", {"backendUrl": target.replace("http:", "ws:") + "/ws/extension", "token": SECRET})

    def capture(name):
        assert page.evaluate("document.body.scrollWidth <= document.body.clientWidth"), name
        if args.screenshots:
            args.screenshots.mkdir(parents=True, exist_ok=True)
            page.locator("body").screenshot(path=args.screenshots / f"{name}.png", animations="disabled")

    env = {**os.environ, "SOCIALLENS_DATA_DIR": str(home / "test data"), "SOCIALLENS_HEALTH_INTERVAL_MIN": "0",
           "SOCIALLENS_PRUNE_INTERVAL_H": "0", "SOCIALLENS_DOWNLOAD_PROXY": "off", "PYTHONUTF8": "1"}
    url = f"http://127.0.0.1:{port}"
    connect(url)
    page = ctx.new_page()
    # A packaged action popup is initially measured in a narrow viewport.
    # A regular tab by itself cannot catch sizing regressions here.
    origin = worker.url.rsplit("/", 1)[0]
    page.goto(origin + "/work.html")
    page.evaluate("""async () => {
        localStorage.sl_lang = 'zh';
        await chrome.action.openPopup();
    }""")
    page.wait_for_function("""() => {
        const popup = chrome.extension.getViews({type: 'popup'})[0];
        return popup?.document.querySelector('#intent')?.value === 'install';
    }""", timeout=15000)
    width = page.evaluate("""() => {
        const popup = chrome.extension.getViews({type: 'popup'})[0];
        const width = popup.innerWidth;
        popup.close();
        return width;
    }""")
    assert 375 <= width <= 400, f"Unexpected toolbar popup width: {width}"
    print(f"Chromium action popup opened at {width}px", flush=True)
    page.set_viewport_size({"width": 384, "height": 600})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)[:120]))
    page.add_init_script("""
        if (location.protocol === 'chrome-extension:') {
            if (!localStorage.sl_lang) localStorage.sl_lang = 'zh';
            Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {
                if (window.rejectCopy) throw new Error('Denied');
                window.copied = text;
            }}});
        }
    """)
    page.goto(origin + "/popup.html")
    at = page.locator
    task = at("#intent")
    expect(task).to_have_value("install", timeout=15000)
    expect(at("#source-mode")).to_be_hidden()
    expect(at("#open")).to_be_hidden()
    expect(at("#sites")).to_be_hidden()
    capture("01-install")
    at("#client").select_option("codex")
    at("#copy").click()
    prompt = page.evaluate("window.copied")
    assert "sociallens agent setup --client codex" in prompt
    assert f"--port {port}" in prompt and f"v{__version__}" in prompt
    assert SECRET not in prompt and "chrome-extension:" not in prompt
    expect(at("#notice")).to_contain_text("已复制")
    page.evaluate("window.rejectCopy = true")
    at("#copy").click()
    expect(at("#prompt")).to_be_visible()
    assert at("#prompt").evaluate("el => el.selectionStart === 0 && el.selectionEnd === el.value.length")
    capture("02-manual-copy")
    at("#preview summary").click()
    at("#manual-toggle").click()
    expect(at("#commands")).to_contain_text(f"sociallens agent start --port {port}")
    page.evaluate("localStorage.sl_lang = 'en'")
    page.emulate_media(color_scheme="dark")
    page.reload()
    expect(task).to_have_value("install", timeout=10000)
    expect(at("#client")).to_have_value("codex")
    expect(at("#copy")).to_contain_text("Copy setup prompt")
    capture("03-install-en-dark")
    page.evaluate("localStorage.sl_lang = 'zh'")
    page.emulate_media(color_scheme="light")
    page.reload()
    expect(task).to_have_value("install", timeout=10000)
    print("First use, clipboard fallback, local-only prompt, language and manual setup passed", flush=True)
    try:
        server = run_cli(args.python, env, port, "start")
        assert server["version"] == __version__
        expect(task).to_have_value("example", timeout=18000)
        expect(at("#conn")).to_contain_text(f"v{__version__}")
        expect(at("#open")).to_be_visible()
        expect(at("#assistant")).to_be_visible()
        at("#copy").click()
        assert "comment_digest" in page.evaluate("window.copied")
        at("#sites summary").click()
        expect(at("#platforms")).to_contain_text("公开可读")
        expect(at("#platforms")).to_contain_text("去登录")
        capture("04-connected")
        server = run_cli(args.python, env, port, "check")
        assert "youtube" in server["platforms"]["public"]
        assert "xiaohongshu" in server["platforms"]["sign_in_needed"]
        with ThreadPoolExecutor(1) as pool:
            pool.submit(asyncio.run, tools(args.python, env, port)).result(timeout=45)
        at("#sites summary").click()
        entries = skill_catalog.catalog(skill_catalog.source_dir())
        assert len(entries) == 5
        for value, entry in entries.items():
            task.select_option(value)
            expect(at("#client")).to_be_hidden()
            at("#live").check()
            at("#copy").click()
            assert page.evaluate("window.copied") == entry["zh"]["prompt"]
            at("#demo").check()
            expect(at("#notice")).to_be_empty()
            expect(at("#task-hint")).to_have_text(entry["zh"]["demo"])
            expect(at("#copy")).to_contain_text("复制演示提示词")
            if value == "research":
                capture("04-demo")
            at("#copy").click()
            demo = page.evaluate("window.copied")
            assert f'get_skill_example(skill="{entry["name"]}", language="zh")' in demo
            assert "虚构" in demo and SECRET not in demo and "https:" not in demo
            assert page.evaluate("document.body.scrollWidth <= 384")
        page.evaluate("localStorage.sl_lang = 'en'")
        page.emulate_media(color_scheme="dark")
        page.reload()
        expect(task).to_have_value("example", timeout=10000)
        task.select_option("tracking")
        at("#demo").check()
        expect(at("#copy")).to_contain_text("Copy demo prompt")
        at("#copy").click()
        assert 'skill="sociallens-tracking", language="en"' in page.evaluate("window.copied")
        assert page.evaluate("document.body.scrollWidth <= 384")
        capture("04-demo-en-dark")
        page.evaluate("localStorage.sl_lang = 'zh'")
        page.emulate_media(color_scheme="light")
        print("Five real prompts and five synthetic demos match the installed Agent tools", flush=True)
        at("#configure").click()
        expect(task).to_have_value("configure")
        expect(at("#source-mode")).to_be_hidden()
        expect(at("#task-hint")).to_be_hidden()
        at("#client").select_option("claude")
        at("#copy").click()
        config = page.evaluate("window.copied")
        assert "--client claude" in config and ".whl" not in config and SECRET not in config
        assert "skill demo" not in config
        page.reload()
        expect(task).to_have_value("example", timeout=10000)
        with ctx.expect_page() as workspace:
            at("#open").click()
        workspace.value.wait_for_url(url + "/ui/**")
        workspace.value.goto(url + "/ui/#/setup")
        expect(workspace.value.locator("#ck-agent-ready")).to_be_visible()
        expect(workspace.value.locator("#ck-install-steps")).to_be_hidden()
        workspace.value.close()
        print("Automatic connection, public vs sign-in, live status + list_platforms, workspace passed", flush=True)
    finally:
        run_cli(args.python, env, port, "stop")
    expect(task).to_have_value("start", timeout=15000)
    capture("05-restart")
    at("#copy").click()
    assert "agent start" in page.evaluate("window.copied")
    assert ".whl" not in page.evaluate("window.copied")

    for version, intent in (("0.1.0", "upgrade"), ("99.0.0", "extension")):
        def change_version(app, version=version):
            app.state.sl.hub._backend_version = version

        with isolated_server(change_version) as (base, calls):
            connect(base)
            expect(task).to_have_value(intent, timeout=15000)
            at("#copy").click()
            assert SECRET not in page.evaluate("window.copied")
            assert not calls
            capture("06-" + intent)

    def deny(app):
        app.state.sl.hub._allowed_origins = set()

    with isolated_server(deny) as (base, calls):
        connect(base)
        expect(at("#welcome")).to_have_text("连接被拒绝", timeout=15000)
        expect(task).to_have_value("repair")
        at("#copy").click()
        assert SECRET not in page.evaluate("window.copied") and not calls
        capture("07-repair")
    assert not errors, errors
    print("Stopped service, outdated backend, outdated extension and connection rejection passed", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--extension", type=Path, default=DEFAULT_EXTENSION)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    folder = args.extension.absolute()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == __version__
    # Do not allow the extension's initial connection to hit a real user's service.
    with socket.socket() as guard, socket.socket() as free:
        guard.bind(("127.0.0.1", agent_service.DEFAULT_PORT))
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        with tempfile.TemporaryDirectory(prefix="sociallens-onboarding-") as temp, sync_playwright() as pw:
            home = Path(temp)
            ctx = pw.chromium.launch_persistent_context(
                str(home / "profile"), channel="chromium", headless=True, locale="zh-CN",
                args=[f"--disable-extensions-except={folder}", f"--load-extension={folder}", "--disable-background-networking"],
            )
            try:
                worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
                exercise(ctx, worker, home, args, port)
            finally:
                ctx.close()


if __name__ == "__main__":
    main()
