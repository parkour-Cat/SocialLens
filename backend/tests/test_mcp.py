"""MCP shell: a real backend on a free port, the MCP server as a stdio subprocess, talked to with
the SDK client. No extension is connected, so data tools must surface `extension_offline` as tool
errors while system tools work."""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from functools import partial

import httpx
import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from sociallens.config import Settings
from sociallens.digest import comment_digest
from sociallens.main import create_app
from sociallens.mcp.server import build_server

EXPECTED_TOOLS = {
    "status",
    "list_platforms",
    "get_capabilities",
    "resume",
    "get_task",
    "search",
    "get_post",
    "get_comments",
    "get_user",
    "get_user_posts",
    "get_feed",
    "get_trending",
    "get_replies",
    "get_transcript",
    "download",
    "collect",
    "list_downloads",
    "comment_digest",
    "resolve",
    "run_action",
    "search_cache",
}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def backend_url(tmp_path):
    port = _free_port()
    app = create_app(Settings(data_dir=tmp_path / "data", port=port, log_level="WARNING"))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        raise RuntimeError("backend did not start")
    yield url
    server.should_exit = True
    thread.join(10)


def _params(backend_url: str) -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", "sociallens.mcp"], env={**os.environ, "SOCIALLENS_URL": backend_url})


def _payload(result) -> dict:
    if result.structured_content:
        return result.structured_content
    return json.loads(result.content[0].text)


async def test_tools_and_system_calls(backend_url):
    async with stdio_client(_params(backend_url)) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == "sociallens"
            assert "SocialLens" in (init.instructions or "")

            tools = {t.name for t in (await session.list_tools()).tools}
            assert EXPECTED_TOOLS <= tools
            assert "action_health" in tools
            checks = _payload(await session.call_tool("action_health", {"platform": "bilibili"}))
            assert list(checks["data"]["platforms"]) == ["bilibili"]
            assert checks["data"]["summary"]["untested"] > 0

            st = _payload(await session.call_tool("status", {}))
            assert st["data"]["extension"]["online"] is False

            platforms = _payload(await session.call_tool("list_platforms", {}))
            ids = {p["id"]: p for p in platforms["data"]}
            assert {"bilibili", "xiaohongshu", "douyin", "youtube", "x"} <= set(ids)
            assert ids["youtube"]["login_url"] and not ids["youtube"]["logged_in"]  # None: no extension connected
            assert ids["youtube"]["login_required"] is None
            assert "get_comments" in ids["bilibili"]["actions"] and "echo" not in ids["bilibili"]["actions"]

            caps = _payload(await session.call_tool("get_capabilities", {"platform": "bilibili"}))
            assert "search_posts" in json.dumps(caps)
            assert not any(c["internal"] for c in caps["data"]["capabilities"])

            prompts = {pr.name: pr for pr in (await session.list_prompts()).prompts}
            assert {a.name for a in prompts["analyze_comments"].arguments} >= {"link"}
            got = await session.get_prompt("analyze_comments", {"link": " https://b23.tv/BV1xx "})
            text = got.messages[0].content.text
            assert 'comment_digest(url="https://b23.tv/BV1xx", limit=200)' in text and "verbatim" in text
            assert "stats.without_likes" in text and "stats.fetched" in text

            expanded = await session.get_prompt("analyze_comments", {"link": "BV1xx", "limit": "500", "max_pages": "40"})
            assert 'comment_digest(url="BV1xx", limit=500, max_pages=40)' in expanded.messages[0].content.text

            r = _payload(await session.call_tool("resolve", {"link": "https://www.bilibili.com/video/BV1rpWjevEip?p=1"}))
            assert r["data"]["platform"] == "bilibili" and r["data"]["id"] == "BV1rpWjevEip"


@pytest.mark.parametrize(("source", "path", "query"), [
    ({"url": "BV1rpWjevEip"}, "/api/v1/comments/digest", {"url": "BV1rpWjevEip"}),
    ({"platform": "xiaohongshu", "post_id": "note", "xsec_token": "demo"},
     "/api/v1/xiaohongshu/posts/note/comments/digest", {"xsec_token": "demo"}),
])
async def test_comment_digest_forwards_sampling_options(monkeypatch, source, path, query):
    # Exercise MCP argument defaults and the actual HTTP query without an extension.
    def echo(request):
        return httpx.Response(200, json={"success": True, "path": request.url.path, "params": dict(request.url.params)})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(echo)))
    server = build_server()
    for options in [{}, {"include_post": False}, {"limit": 500, "max_pages": 40}]:
        result = await server.call_tool("comment_digest", {**source, **options})
        expected = {**query, "limit": "200", "include_post": "true"}
        expected.update({k: str(v).lower() for k, v in options.items()})
        assert _payload(result) == {"path": path, "params": expected}


async def test_mcp_digest_hides_display_names_even_with_an_older_backend(monkeypatch):
    comments = [{"id": str(i), "author": {"name": "PrivateName", "id": "a"},
                 "content": "hello", "likes": i} for i in range(2)]
    digest = comment_digest(comments, {"author": {"name": "PrivateCreator"}}, top_n=1)

    def respond(request):
        return httpx.Response(200, json={"success": True, "data": digest})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
    server = build_server()
    source = {"platform": "youtube", "post_id": "example"}
    masked = _payload(await server.call_tool("comment_digest", source))["data"]
    assert "Private" not in str(masked)
    assert masked["stats"]["repeat_authors"][0]["comments"] == 2
    assert masked["top_comments"][0]["author_ref"] == masked["others"][0]["author_ref"]
    shown = _payload(await server.call_tool("comment_digest", {**source, "hide_authors": False}))["data"]
    assert shown["post"]["author"] == "PrivateCreator" and shown["others"][0]["author"] == "PrivateName"


async def test_comment_digest_preserves_unknown_and_zero_likes(monkeypatch):
    digest = comment_digest([{"content": "unknown"}, {"content": "zero", "likes": 0}])

    def respond(request):
        return httpx.Response(200, json={"success": True, "data": digest})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
    result = await build_server().call_tool("comment_digest", {"platform": "youtube", "post_id": "example"})
    data = _payload(result)["data"]
    assert data["stats"]["without_likes"] == 1 and data["stats"]["likes"]["top20_share"] is None
    assert data["top_comments"][0]["likes"] == 0 and data["others"][0]["likes"] is None


async def test_creator_tools_serve_private_library_and_tracking_without_browser(backend_url):
    server = build_server(backend_url)
    async with httpx.AsyncClient(base_url=backend_url) as client:
        result = await client.post("/api/v1/library", json={
            "kind": "report", "title": "复盘", "content": "示例字幕导出", "tags": ["剪辑"],
        })
        item = result.json()["data"]
        await client.post("/api/v1/tracking", json={"platform": "youtube", "user_id": "@example"})
    matches = _payload(await server.call_tool("search_library", {"q": "字幕", "tag": "剪辑"}))
    assert matches["data"]["items"][0]["id"] == item["id"]
    read = _payload(await server.call_tool("get_library_item", {"item_id": item["id"], "start": 2, "length": 2}))
    assert read["data"]["content"] == "字幕" and read["data"]["next_start"] == 4
    tracked = _payload(await server.call_tool("tracked_accounts", {}))
    assert tracked["data"][0]["user_id"] == "@example"


async def test_creator_research_tools_forward_user_limits(monkeypatch):
    def echo(request):
        return httpx.Response(200, json={"success": True, "path": request.url.path, "input": json.loads(request.content)})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(echo)))
    server = build_server()
    for tool, route, args in [
        ("comment_report", "/api/v1/research/report", {"url": "BVdemo", "limit": 45, "focus": ["运费"]}),
        ("research_topics", "/api/v1/research/topics", {"keyword": "做饭", "platforms": ["youtube", "douyin"],
                                                       "posts_per_platform": 2, "limit": 25, "max_pages": 3}),
    ]:
        result = _payload(await server.call_tool(tool, args))
        assert result["path"] == route
        assert all(result["input"][key] == value for key, value in args.items())


async def test_search_cache_forwards_query_params(monkeypatch):
    def echo(request):
        return httpx.Response(200, json={"success": True, "path": request.url.path, "params": dict(request.url.params)})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(echo)))
    result = await build_server().call_tool("search_cache", {"q": "露营", "kind": "all", "platform": "bilibili", "min_likes": 10, "order": "likes"})
    assert _payload(result) == {
        "path": "/api/v1/items",
        "params": {"q": "露营", "kind": "all", "platform": "bilibili", "min_likes": "10", "order": "likes", "limit": "50", "offset": "0"},
    }


async def test_data_tool_errors_without_extension(backend_url):
    async with stdio_client(_params(backend_url)) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            res = await session.call_tool("search", {"platform": "bilibili", "keyword": "露营"})
            assert res.is_error
            assert "extension_offline" in res.content[0].text

            res = await session.call_tool("comment_digest", {"platform": "bilibili", "post_id": "BV1xx"})
            assert res.is_error and "extension_offline" in res.content[0].text
            res = await session.call_tool("comment_digest", {"url": "https://www.bilibili.com/video/BV1rpWjevEip"})
            assert res.is_error and "extension_offline" in res.content[0].text
            res = await session.call_tool("comment_digest", {})
            assert res.is_error and "pass url" in res.content[0].text

            res = await session.call_tool("get_post", {"platform": "nope", "post_id": "1"})
            assert res.is_error and "unknown_platform" in res.content[0].text

            res = await session.call_tool("search", {"platform": "bilibili", "keyword": "x", "type": "video"})
            assert res.is_error and "type must be" in res.content[0].text

            res = await session.call_tool("run_action", {"platform": "bilibili", "action": "echo"})
            assert res.is_error and "unsupported" in res.content[0].text
            res = await session.call_tool("run_action", {"platform": "bilibili", "action": "get_post", "params": {"id": "BV1xx"}})
            assert res.is_error and "extension_offline" in res.content[0].text


async def test_resources(backend_url):
    async with stdio_client(_params(backend_url)) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            uris = {str(r.uri) for r in (await session.list_resources()).resources}
            assert "sociallens://platforms" in uris
            body = json.loads((await session.read_resource("sociallens://platforms")).contents[0].text)
            assert any(p["id"] == "kuaishou" for p in body["data"])
            raw = json.loads((await session.read_resource("sociallens://raw/bilibili/today")).contents[0].text)
            assert raw["data"] == []


@pytest.mark.parametrize("mode", ["--start-backend", "--start-on-connect"])
async def test_local_agent_startup_and_recovery(tmp_path, monkeypatch, mode):
    from sociallens import __version__, agent_service

    port = _free_port()
    monkeypatch.setenv("SOCIALLENS_DATA_DIR", str(tmp_path / "mcp data"))
    monkeypatch.setenv("SOCIALLENS_HEALTH_INTERVAL_MIN", "0")
    params = StdioServerParameters(command=sys.executable,
                                   args=["-I", "-m", "sociallens.mcp", mode, "--port", str(port)],
                                   env={**os.environ, "SOCIALLENS_URL": "http://example.invalid"})
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await session.list_tools()
                expected = "offline" if mode == "--start-backend" else "ready"
                listing = _payload(await session.call_tool("get_skill_example", {}))["data"]["skills"]
                assert len(listing) == 5
                for entry in listing:
                    sample = _payload(await session.call_tool("get_skill_example", {"skill": entry["name"]}))["data"]
                    assert sample["synthetic"] is True and sample["material"]
                assert (await session.call_tool("get_skill_example", {"skill": "../invalid"})).is_error
                assert agent_service.probe(port)["state"] == expected
                first = _payload(await session.call_tool("status", {}))
                assert first["data"]["backend_version"] == __version__
                if mode == "--start-backend":
                    assert agent_service.stop(port)["state"] == "offline"
                    again = _payload(await session.call_tool("list_platforms", {}))
                    assert "bilibili" in {p["id"] for p in again["data"]}
    finally:
        agent_service.stop(port)


def test_managed_mcp_will_not_launch_for_a_remote_or_ambiguous_address():
    for target in ("https://remote.invalid", "http://127.0.0.1:17800/path", "http://me@127.0.0.1:17800"):
        with pytest.raises(ValueError):
            build_server(target, start_backend=True)
