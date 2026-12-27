"""Exercise the setup console against a local server and a simulated extension.

    uv run --project backend --extra dev --frozen python scripts/e2e_setup.py
"""
from __future__ import annotations

import argparse
import json
import threading
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from websockets.sync.client import connect

from e2e_research import capture, isolated_server
from sociallens import __version__, updates
from sociallens.config import Settings
from sociallens.platforms.registry import build_registry

FIXTURES = Path(__file__).resolve().parents[1] / "backend/tests/fixtures/xiaohongshu"
URL = "https://www.xiaohongshu.com/explore/123456789012345678901234?xsec_token=synthetic-secret"


def configure(app):
    adapter = app.state.sl.registry.get("xiaohongshu")
    adapter.rate_limit = replace(adapter.rate_limit, interval_s=0, jitter_s=0)
    adapter.action_rate_limits = {}


@contextmanager
def simulated_extension(base, calls):
    with connect(base.replace("http:", "ws:") + "/ws/extension", proxy=None,
                 origin=f"chrome-extension://{Settings().extension_id}") as ws:
        actions = {a.id: [k for k, c in a.capabilities.items() if not c.internal] for a in build_registry().all()}
        ws.send(json.dumps({"type": "auth", "extension_version": __version__, "actions": actions}))
        assert json.loads(ws.recv(timeout=4))["type"] == "hello"
        ws.send(json.dumps({"type": "tab.state", "platform": "xiaohongshu", "logged_in": True, "tab_ids": [1]}))

        def respond():
            for raw in ws:
                message = json.loads(raw)
                if message["type"] == "ping":
                    ws.send('{"type":"pong"}')
                if message["type"] != "task.dispatch":
                    continue
                assert message["platform"] == "xiaohongshu"
                action = message["action"]
                if action == "get_comments" and message["params"].get("more"):
                    action += "_page2"
                calls.append(action)
                payload = json.loads((FIXTURES / f"{action}.json").read_text(encoding="utf-8"))
                if action == "get_comments":
                    payload["body"]["data"]["has_more"] = True
                ws.send(json.dumps({"type": "task.result", "id": message["id"], "ok": True, "payload": payload}))

        worker = threading.Thread(target=respond, daemon=True)
        worker.start()
        try:
            yield
        finally:
            ws.close()
            worker.join(timeout=5)


def exercise(page, base, calls, folder, check):
    at = page.locator
    page.goto(base + "/ui/#/search")
    at(".ck-entry").click()
    expect(at("#ck-connection")).to_contain_text("等待连接")
    expect(at("#ck-install-steps")).to_be_visible(timeout=2400)
    assert not check.called
    capture(page, folder, "installation")
    at(".ck-guide a[href$='tab=checks']").click()
    expect(at(".ck-table")).to_be_visible()
    assert not calls
    at("#ck-verify [name=url]").fill(URL)
    at("#ck-verify button").click()
    expect(at("#ck-result")).to_contain_text("扩展未连接")
    expect(at("#ck-result")).to_contain_text("0 / 3")
    expect(at("#ck-state")).to_have_value("all")
    with simulated_extension(base, calls):
        at("#ck-refresh").click()
        expect(at("#ck-connection")).to_contain_text("已连接")
        expect(at("#ck-verify [name=url]")).to_have_value(URL)
        at("#ck-verify [name=keyword]").fill("示例")
        at("#ck-verify button").click()
        expect(at("#ck-result")).to_contain_text("4 / 4")
        expect(at("#ck-rows")).to_contain_text("1 条新记录")
        expect(at("#ck-platform")).to_have_value("xiaohongshu")
        expect(at("#ck-rows tbody tr")).to_have_count(4)
        assert calls == ["search_posts", "get_post", "get_comments", "get_comments_page2"]
        at("#ck-verify [name=url]").fill("")
        capture(page, folder, "checks")
        at("#ck-action").select_option("get_comments")
        at("#ck-metrics [data-state=ok]").click()
        expect(at("#ck-rows tbody tr")).to_have_count(2)
        with page.expect_download() as event:
            at("#ck-export").click()
        raw = event.value.path().read_text(encoding="utf-8")
        assert len(json.loads(raw)) == 2 and "synthetic-secret" not in raw and "示例" not in raw
        assert not check.called
        page.set_viewport_size({"width": 390, "height": 844})
        page.emulate_media(color_scheme="dark")
        capture(page, folder, "checks-mobile")
        at(".ck-tabs [href$='updates']").click()
        at("#ck-update").click()
        expect(at("#ck-update-result")).to_contain_text("v10.2.0")
        check.assert_called_once_with()
        capture(page, folder, "updates-mobile")
        at(".ck-tabs [href$='guide']").click()
        expect(at("#ck-install-steps")).to_be_hidden()
        expect(at("#ck-agent-ready")).to_contain_text("配置 Agent")
        expect(at("#ck-manual .ck-command")).to_be_hidden()
        at("#ck-manual summary").click()
        expect(at("#ck-manual .ck-command")).to_contain_text("desktop")
        at("#ck-manual summary").click()
        at("#ck-login").select_option("xiaohongshu")
        expect(at("#ck-site")).to_contain_text("已登录")
        capture(page, folder, "installation-mobile")
        at("#ck-live [href='#/status']").click()
        at(".ck-status [href$='checks']").click()
        expect(at("#ck-platform")).to_have_value("")
        at("#ck-state").select_option("ok")
        expect(at("#ck-rows tbody tr")).to_have_count(4)
        page.evaluate("localStorage.setItem('sl_lang','en')")
        page.reload()
        expect(at(".ck h1")).to_have_text("Setup & checks")
        expect(at("#ck-rows")).to_contain_text("Comments")
        capture(page, folder, "checks-english")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    folder = parser.parse_args().screenshots
    errors = []
    with isolated_server(configure) as (base, calls), sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(locale="zh-CN", viewport={"width": 1280, "height": 950}, color_scheme="light")
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
        try:
            with patch.object(updates, "check", return_value={"available": True, "latest": "10.2.0", "url": updates.REPO}) as check:
                exercise(page, base, calls, folder, check)
            assert not errors, errors
        except Exception:
            print("Console errors:", errors)
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / "setup-failure.png")
            raise
        finally:
            browser.close()
    print(f"Setup passed (local HTTP and WebSocket, {len(calls)} simulated reads, desktop and mobile).")


if __name__ == "__main__":
    main()
