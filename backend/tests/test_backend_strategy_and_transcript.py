"""Tests for strategy='backend' (no-browser public fetches + fallback) and unified transcripts."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import httpx

from sociallens.mcp.server import build_server
from sociallens.platforms.bilibili import parsers as bp
from sociallens.platforms.youtube import parsers as yp
from test_extension_link import _auth, _next_dispatch, _open


def test_reddit_backend_strategy_works_without_extension(client, monkeypatch):
    payload = {
        "data": {
            "children": [
                {
                    "kind": "t3",
                    "data": {
                        "id": "abc123",
                        "title": "Public Reddit Post",
                        "selftext": "Hello",
                        "author": "alice",
                        "subreddit": "python",
                        "permalink": "/r/python/comments/abc123/public_reddit_post/",
                        "score": 42,
                        "num_comments": 5,
                        "created_utc": 1760000000,
                    },
                }
            ]
        }
    }

    def handler(request):
        assert request.url.host == "www.reddit.com"
        assert request.url.path == "/r/popular.json"
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))
    r = client.get("/api/v1/reddit/trending")
    assert r.status_code == 200, r.text
    items = r.json()["data"]["items"]
    assert len(items) == 1 and items[0]["id"] == "abc123" and items[0]["metrics"]["likes"] == 42


def test_reddit_backend_403_falls_back_to_extension(client, monkeypatch):
    def handler(request):
        return httpx.Response(403, text="blocked")

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))
    ext_payload = {
        "data": {
            "children": [
                {
                    "kind": "t3",
                    "data": {
                        "id": "ext999",
                        "title": "Via Extension",
                        "author": "bob",
                        "subreddit": "python",
                        "permalink": "/r/python/comments/ext999/via_extension/",
                        "score": 7,
                        "num_comments": 1,
                        "created_utc": 1760000000,
                    },
                }
            ]
        }
    }
    with _open(client) as ws:
        _auth(ws, actions={"reddit": ["get_trending"]})
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(client.get, "/api/v1/reddit/trending")
            msg = _next_dispatch(ws)
            assert msg["platform"] == "reddit" and msg["action"] == "get_trending" and msg["strategy"] == "call"
            ws.send_json({"type": "task.result", "id": msg["id"], "ok": True, "payload": ext_payload})
            r = fut.result(timeout=5)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["items"][0]["id"] == "ext999"


def test_youtube_parse_transcript_formats():
    j3 = json.dumps({
        "events": [
            {"tStartMs": 0, "dDurationMs": 2500, "segs": [{"utf8": "Hello "}, {"utf8": "world"}]},
            {"tStartMs": 2500, "dDurationMs": 1500, "segs": [{"utf8": "\n"}]},
            {"tStartMs": 3000, "dDurationMs": 2000, "segs": [{"utf8": "Second line"}]},
        ]
    })
    out_j3 = yp.parse_get_transcript({"post_id": "v1", "format": "json3", "language": "en", "source": "manual", "available_languages": ["en"], "payload": j3})
    assert out_j3["platform"] == "youtube" and out_j3["source"] == "manual"
    assert out_j3["segments"] == [{"start": 0.0, "duration": 2.5, "text": "Hello world"}, {"start": 3.0, "duration": 2.0, "text": "Second line"}]
    assert out_j3["text"] == "Hello world\nSecond line"

    xml = '<transcript><text start="1.2" dur="3.4">Hi &amp; bye</text></transcript>'
    out_xml = yp.parse_get_transcript({"post_id": "v1", "format": "xml", "language": "en", "payload": xml})
    assert out_xml["segments"] == [{"start": 1.2, "duration": 3.4, "text": "Hi & bye"}]

    vtt = "WEBVTT\nKind: captions\n\n00:00:01.000 --> 00:00:03.500\n<c>Line one</c>\n\n00:00:03.500 --> 00:00:05.000\nLine one\n\n00:00:05.000 --> 00:00:07.000\nLine two\n"
    out_vtt = yp.parse_get_transcript({"post_id": "v1", "format": "vtt", "language": "en", "payload": vtt})
    assert [s["text"] for s in out_vtt["segments"]] == ["Line one", "Line two"]


def test_youtube_transcript_rest_without_extension(client, monkeypatch):
    player = {
        "captions": {
            "playerCaptionsTracklistRenderer": {
                "captionTracks": [
                    {"baseUrl": "https://www.youtube.com/api/timedtext?v=abc&lang=en", "languageCode": "en", "kind": "asr"},
                    {"baseUrl": "https://www.youtube.com/api/timedtext?v=abc&lang=zh-CN", "languageCode": "zh-CN"},
                ]
            }
        }
    }
    html = f"<html><script>var ytInitialPlayerResponse = {json.dumps(player)};</script></html>"
    sub_json3 = json.dumps({"events": [{"tStartMs": 1000, "dDurationMs": 2000, "segs": [{"utf8": "你好世界"}]}]})

    def handler(request):
        if request.url.path == "/watch":
            return httpx.Response(200, text=html)
        if request.url.path == "/api/timedtext":
            assert request.url.params.get("lang") == "zh-CN"  # manual preferred over asr
            return httpx.Response(200, text=sub_json3)
        return httpx.Response(404)

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))
    r = client.get("/api/v1/youtube/posts/abc/transcript")
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["language"] == "zh-CN" and data["source"] == "manual"
    assert data["available_languages"] == ["en", "zh-CN"]
    assert data["text"] == "你好世界"


def test_bilibili_parse_transcript():
    raw = {
        "post_id": "BV1xx",
        "track": {"lan": "ai-zh", "ai_type": 1},
        "tracks": [{"lan": "ai-zh"}, {"lan": "en-US"}],
        "body": [{"from": 0.5, "to": 2.0, "content": "大家好"}, {"from": 2.0, "to": 4.5, "content": "欢迎收看"}],
    }
    out = bp.parse_get_transcript(raw)
    assert out["platform"] == "bilibili" and out["post_id"] == "BV1xx"
    assert out["language"] == "ai-zh" and out["source"] == "ai"
    assert out["available_languages"] == ["ai-zh", "en-US"]
    assert out["text"] == "大家好\n欢迎收看"
    assert out["segments"][0] == {"start": 0.5, "duration": 1.5, "text": "大家好"}

    manual = bp.parse_get_transcript({**raw, "track": {"lan": "zh-CN", "ai_type": 0}})
    assert manual["source"] == "manual"


async def test_mcp_exposes_get_transcript():
    tools = {t.name for t in await build_server().list_tools()}
    assert "get_transcript" in tools
