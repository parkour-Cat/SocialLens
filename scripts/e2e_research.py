"""Real console + HTTP API, isolated local database and synthetic site responses.

    uv run --project backend --extra dev python scripts/e2e_research.py
    # Optional: --screenshots <folder>
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import socket
import tempfile
import threading
import time
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import uvicorn
from playwright.sync_api import Page, expect, sync_playwright

from sociallens.config import Settings
from sociallens.main import create_app

VIDEO = "BV1example01"
LINK = f"https://www.bilibili.com/video/{VIDEO}"


def post(platform="bilibili", key=VIDEO, likes=12):
    return {
        "platform": platform, "id": key, "type": "video", "title": f"示例短片 · {key}",
        "content": "这段正文应当可以单独收藏", "author": {"id": "123", "name": "示例作者"},
        "metrics": {"likes": likes, "views": 135, "comments": 2}, "url": LINK if platform == "bilibili" else None,
    }


@contextmanager
def isolated_server(configure=None):
    with tempfile.TemporaryDirectory(prefix="sl-console-") as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = create_app(Settings(host="127.0.0.1", port=port, data_dir=Path(temp), log_level="WARNING",
                                  health_interval_min=0, prune_interval_h=0, download_proxy="off"))
        calls = []

        async def fake_run(platform, action, params):
            calls.append((platform, action))
            if action == "get_user_posts":
                n = calls.count((platform, action))
                items = [post(likes=12 if n == 1 else 17)]
                if n > 1:
                    items.append(post(key="second"))
                result = {"items": items}
            elif action == "get_transcript":
                result = {"text": "示例字幕第一行\n示例字幕第二行", "language": "zh"}
            elif action == "search_posts":
                result = {"items": [post(platform)]}
            elif action == "get_post":
                result = post(platform)
            elif action == "get_comments":
                result = {"items": [
                    {"platform": platform, "id": "1", "post_id": VIDEO, "author": {"id": "u1", "name": "sample"},
                     "content": "请问怎么导出字幕？", "likes": 0},
                    {"platform": platform, "id": "2", "post_id": VIDEO, "author": {"id": "u2", "name": "tester"},
                     "content": "不用再讲字幕导出了。", "likes": None},
                ]}
            else:
                raise AssertionError(action)
            return SimpleNamespace(id=f"fixture-{len(calls)}", result=result)

        if configure:
            configure(app)
        else:
            app.state.sl.tasks.run = fake_run
            app.state.sl.db.upsert_items("posts", "bilibili", [post()])
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        try:
            # Suppress the local server's startup token.
            with redirect_stdout(io.StringIO()):
                thread.start()
                deadline = time.monotonic() + 10
                while not server.started:
                    if not thread.is_alive() or time.monotonic() > deadline:
                        raise RuntimeError("Console did not start")
                    time.sleep(0.02)
            yield f"http://127.0.0.1:{port}", calls
        finally:
            server.should_exit = True
            thread.join(10)
            logging.shutdown()


def digest(site: str, title: str) -> dict:
    data = {"platform": site, "data": {"post": {"id": "offline", "title": title}, "top_comments": [
        {"ref": "T1", "author_ref": "A1", "text": "求一份字幕导出教程。"},
    ]}}
    return {"name": site + ".json", "mimeType": "application/json", "buffer": json.dumps(data).encode()}


def capture(page, folder, name):
    assert page.locator("#main").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), name
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=folder / (name + ".png"), animations="disabled")


def save(page: Page, tag: str):
    editor = page.locator("dialog[open]")
    expect(editor).to_be_visible()
    editor.locator("[name=tags]").fill(tag)
    editor.locator("button[type=submit]").click()
    expect(editor).to_have_count(0)


def exercise(page: Page, base: str, calls: list, folder: Path | None):
    at = page.locator
    page.goto(base + "/ui/#/search")
    at(".rs-entry").click()
    expect(at("#rs-target")).to_be_visible()
    capture(page, folder, "start")
    at("[data-demo]").click()
    expect(at(".rs-summary")).to_contain_text("旅行短片")
    expect(at(".rs-theme").first).to_contain_text("3 条主评 · 3 个账号")
    expect(at(".rs-theme").first).to_contain_text("电脑端已经有")
    expect(at(".rs-theme").nth(1)).to_contain_text("5 条主评 · 1 个账号")
    capture(page, folder, "report")
    with page.expect_download() as download:
        at('[data-export="report"]').click()
    markdown = download.value.path().read_text(encoding="utf-8")
    assert "虚构示例" in markdown and "T6" in markdown and "T9" in markdown
    at('[data-save-report="report"]').click()
    save(page, "待跟进")
    at("[data-quote]").first.click()
    save(page, "原话")
    at("[data-clear]").click()
    bad_title = "<script>window.BAD=1</script>"
    at("input[type=file]").set_input_files(digest("bilibili", bad_title))
    expect(at(".rs-summary h2")).to_have_text(bad_title)
    assert not page.evaluate("Boolean(window.BAD)")
    at('[href$="tab=topics"]').click()
    at("[data-demo]").click()
    expect(at(".rs-sites > div")).to_have_count(4)
    expect(at(".rs-topic").first).to_contain_text("4 个平台")
    capture(page, folder, "topics")
    at("[data-clear]").click()
    at("input[type=file]").set_input_files([digest("youtube", "第一份"), digest("bilibili", "第二份")])
    expect(at(".rs-sites > div")).to_have_count(2)
    assert not calls, "Offline analysis and saves must not issue platform tasks"

    at("#rs-target").fill("剪辑教学")
    at(".rs-composer [type=submit]").click()
    expect(at(".rs-sites > div")).to_have_count(4)
    expect(at(".rs-topic").first).to_contain_text("4 个平台")
    assert all(calls.count((site, "get_comments")) == 1 for site in ["youtube", "bilibili", "douyin", "xiaohongshu"])
    at('[data-save-report="topics"]').click()
    save(page, "跨平台")
    at('[href$="tab=report"]').click()
    at("#rs-target[type=text]").fill("分享给你 " + LINK + "，点击查看")
    at(".rs-composer [type=submit]").click()
    expect(at(".rs-summary h2")).to_contain_text(VIDEO)
    expect(at("#rs-target")).to_have_value(LINK)
    expect(at(".rs-theme").first).to_contain_text("不用再讲")
    expect(at(".rs-warning").first).to_contain_text("样本有限")

    at('[href$="tab=tracking"]').click()
    at("[data-add]").click()
    at("dialog [name=url]").fill("https://space.bilibili.com/123")
    at("dialog [name=label]").fill("剪辑作者")
    at("dialog [type=submit]").click()
    expect(at("[data-track]")).to_contain_text("首次记录 1 篇")
    at("[data-check]").click()
    expect(at("[data-track]")).to_contain_text("首次出现 1 篇 · 数据变化 1 篇")
    at("[data-history]").click()
    expect(at(".rs-run")).to_have_count(2)
    expect(at(".rs-up")).to_have_text("+5")
    expect(at('.rs-run[open] [href="#/post/bilibili/' + VIDEO + '"]')).to_be_visible()
    capture(page, folder, "tracking")
    at('.rs-run[open] [href="#/post/bilibili/' + VIDEO + '"]').click()
    expect(at("#drawer.full [data-act=drReport]")).to_be_visible()
    at("#drawer [data-act=drReport]").click()
    expect(at("#drawer.open")).to_have_count(0)
    expect(at(".rs-summary h2")).to_contain_text(VIDEO)
    at('[href$="tab=tracking"]').click()
    at("[data-config]").click()
    at("dialog [name=interval]").select_option("24")
    at("dialog [type=submit]").click()
    expect(at("[data-track]")).to_contain_text("每天")
    at("[data-config]").click()
    page.once("dialog", lambda d: d.accept())
    at("dialog [data-remove]").click()
    expect(at("[data-track]")).to_have_count(0)

    page.goto(base + "/ui/#/post/bilibili/" + VIDEO)
    at("[data-act=drSave]").click()
    save(page, "正文")
    at("[data-act=drTranscript]").click()
    expect(at("dialog [name=content]")).to_have_value("示例字幕第一行\n示例字幕第二行")
    save(page, "字幕")
    at("[data-act=drTrack]").click()
    expect(at("dialog [name=user_id]")).to_have_value("123")
    page.keyboard.press("Escape")
    at('[data-act=drTab]').last.click()
    at("#drawer [data-act=rsSaveComment]").first.click()
    save(page, "直接收藏")
    n_reads = calls.count(("bilibili", "get_comments"))
    at("[data-act=drReport]").click()
    expect(at("#drawer.open")).to_have_count(0)
    expect(at(".rs-summary h2")).to_contain_text(VIDEO)
    assert calls.count(("bilibili", "get_comments")) > n_reads
    at('[href$="tab=library"]').click()
    expect(at(".rs-library-row")).to_have_count(6)
    at("[data-add]").click()
    at("dialog [name=title]").fill("后续计划")
    at("dialog [name=content]").fill("评论")
    save(page, "观察")
    expect(at(".rs-library-row")).to_have_count(7)
    capture(page, folder, "library")
    at("[name=q]").fill("后续计划")
    expect(at(".rs-library-row")).to_have_count(1)
    at(".rs-item-title").click()
    at("dialog [name=note]").fill("保留这句批注")
    at("dialog [type=submit]").click()
    expect(at(".rs-annotation")).to_have_text("保留这句批注")
    page.reload()
    expect(at(".rs-library-row")).to_have_count(7)
    at('[data-tag="观察"]').click()
    expect(at(".rs-library-row")).to_have_count(1)
    expect(at(".rs-snippet")).to_have_text("评论")
    at(".rs-item-title").click()
    page.once("dialog", lambda d: d.accept())
    at("dialog [data-remove]").click()
    expect(at(".rs-library-row")).to_have_count(0)
    at('[data-tag=""]').click()
    expect(at(".rs-library-row")).to_have_count(6)
    at("[name=kind]").select_option("transcript")
    expect(at(".rs-library-row")).to_have_count(1)
    expect(at(".rs-snippet")).to_contain_text("第二行")

    page.goto(base + "/ui/#/api")
    expect(at("#api-research details")).to_have_count(14)
    expect(at("#api-research")).to_contain_text("评论分析报告")
    expect(at("#api-research")).to_contain_text("个人知识库")
    expect(at("#api-research")).to_contain_text("top_comments")
    expect(at("#api-research")).to_contain_text("interval_hours")
    expect(at("#api-research")).to_contain_text("user_id")
    page.goto(base + "/ui/#/research?tab=library")
    expect(at(".rs-library-row")).to_have_count(6)
    at("[name=kind]").select_option("transcript")
    expect(at(".rs-library-row")).to_have_count(1)
    page.set_viewport_size({"width": 375, "height": 812})
    page.emulate_media(color_scheme="dark")
    capture(page, folder, "mobile-library")
    at('[href$="tab=report"]').click()
    at("[data-demo]").click()
    expect(at(".rs-metrics")).to_be_visible()
    capture(page, folder, "mobile-report")
    page.evaluate("localStorage.setItem('sl_lang','en')")
    page.reload()
    expect(at("h1")).to_have_text("Research")
    at("[data-demo]").click()
    expect(at(".rs-summary")).to_contain_text("旅行短片")
    capture(page, folder, "mobile-en")
    at('[href$="tab=topics"]').click()
    at("[data-demo]").click()
    expect(at(".rs-topic").first).to_contain_text("4 sites")
    capture(page, folder, "mobile-topics")

    # A long report has a preview in both the original and the library.
    at('[href$="tab=report"]').click()
    at("#rs-target[type=text]").wait_for()
    rows = [{"ref": f"T{i}", "text": f"如何导出字幕？{'示例文字' * 50} end-{i}", "author_ref": f"A{i}"}
            for i in range(1, 301)]
    data = {"platform": "bilibili", "post": {"id": "big", "title": "300 comments"}, "top_comments": rows}
    at("input[type=file]").set_input_files({
        "name": "long.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    expect(at(".rs-summary h2")).to_have_text("300 comments")
    expect(at(".rs-theme .rs-quote")).to_have_count(12)
    at(".rs-theme [data-more-quotes]").click()
    expect(at(".rs-theme .rs-quote")).to_have_count(62)
    at('[data-save-report="report"]').click()
    expect(at("dialog [data-edit-all]")).to_be_visible()
    save(page, "long")
    at('[href$="tab=library"]').click()
    at("[name=q]").fill("end-300")
    expect(at(".rs-library-row")).to_have_count(1)
    at(".rs-item-title").click()
    at("dialog [data-edit-all]").click()
    assert "end-300" in at("dialog [name=content]").input_value()
    page.keyboard.press("Escape")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    folder = parser.parse_args().screenshots
    errors = []
    with isolated_server() as (base, calls), sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(locale="zh-CN", viewport={"width": 1280, "height": 950}, color_scheme="light")
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
        try:
            exercise(page, base, calls, folder)
            assert not errors, errors
        except Exception:
            print("Console errors:", errors)
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / "failure.png")
            raise
        finally:
            browser.close()
    print(f"Research console passed (offline HTTP, {len(calls)} simulated platform calls, desktop + mobile).")


if __name__ == "__main__":
    main()
