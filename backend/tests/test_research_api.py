"""Creator workflows exercise real HTTP, caching, paging and digest building offline."""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sociallens.models.errors import ErrorCode, SocialLensError
from test_extension_link import _auth, _open

SAMPLE = Path(__file__).resolve().parents[2] / "docs/skills/examples/accounts.json"


def test_post_link_report_uses_real_adapter_and_hides_navigation_parameters(client, app, monkeypatch):
    adapter = app.state.sl.registry.get("xiaohongshu")
    monkeypatch.setattr(adapter, "rate_limit", replace(adapter.rate_limit, interval_s=0))
    note_id = "123456789012345678901234"
    note = {"noteId": note_id, "title": "示例作品", "interactInfo": {"commentCount": "100"}}
    comment = {"id": "c1", "content": "字幕怎么导出？", "note_id": note_id,
               "user_info": {"user_id": "user1", "nickname": "ExampleName"}}
    dispatch = AsyncMock(side_effect=[{"detail": {"note": note}}, {"_tab": 7, "data": {"comments": [comment], "has_more": False}}])
    monkeypatch.setattr(app.state.sl.hub, "dispatch", dispatch)
    with _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        r = client.post("/api/v1/research/report", json={
            "url": f"https://www.xiaohongshu.com/explore/{note_id}?xsec_token=demo_private",
            "limit": 30, "max_pages": 2,
        })
    assert r.status_code == 200, r.text
    report = r.json()["data"]
    assert report["post"]["title"] == "示例作品" and report["platform"] == "xiaohongshu"
    assert report["collect"]["count_comparison"] == "below_reported"
    assert report["collect"]["limit"] == 30 and report["collect"]["max_pages"] == 2
    assert report["themes"][0]["label"] == "字幕导出"
    assert dispatch.await_count == 2
    assert "ExampleName" not in r.text and "demo_private" not in r.text


def test_imported_digest_never_needs_an_extension_and_invalid_sources_are_rejected(client):
    digest = json.loads(SAMPLE.read_text(encoding="utf-8"))
    digest["data"]["post"]["url"] = "javascript:alert(1)"
    response = client.post("/api/v1/research/report", json={"digest": digest})
    assert response.status_code == 200
    assert response.json()["data"]["post"]["url"] is None
    assert response.json()["data"]["themes"][0]["accounts"] == 3
    for bad in ({}, {"digest": {}}, {"digest": digest, "url": "BV1xx"}, {"digest": {"others": [None]}},
                {"url": "not a link"}, {"platform": "bilibili"}, {"digest": digest, "limit": 0}):
        assert client.post("/api/v1/research/report", json=bad).status_code in (400, 422)


def test_offline_comparison_keeps_counterarguments_from_a_different_site(client):
    p1 = {"platform": "bilibili", "data": {"post": {"id": "p1"},
          "top_comments": [{"ref": "T1", "text": "想看字幕导出教程", "author_ref": "A1"}]}}
    p2 = {"platform": "youtube", "data": {"post": {"id": "p1"},
          "top_comments": [{"ref": "T1", "text": "不用再讲字幕导出了", "author_ref": "A1"}]}}
    path = "/api/v1/research/compare"
    result = client.post(path, json={"keyword": "字幕导出", "digests": [p1, p2]})
    assert result.status_code == 200
    assert result.json()["data"]["source"] == "imported"
    theme = result.json()["data"]["themes"][0]
    assert theme["platforms"] == ["bilibili"] and theme["posts"] == 1
    assert theme["sources"][1]["opposition"] == ["T1"]
    assert client.post(path, json={"keyword": "x", "digests": [p1, p1]}).status_code == 400


@pytest.mark.parametrize("platforms", [["bilibili", "youtube", "douyin", "xiaohongshu"], ["youtube", "youtube", "bilibili"]])
def test_topic_research_samples_actual_comments_and_keeps_platform_failures_isolated(client, app, monkeypatch, platforms):
    calls = []

    async def run(platform, action, params):
        calls.append((platform, action, params))
        if action == "search_posts":
            if platform == "douyin":
                raise SocialLensError(ErrorCode.NOT_LOGGED_IN, "please log in")
            post = {"id": "p", "title": "作品", "metrics": {"comments": 50}, "raw": {"xsec_token": "private"}}
            result = {"items": [post, post, dict(post, id="q")]}
        else:
            assert action == "get_comments"
            if platform == "xiaohongshu":
                assert params["xsec_token"] == "private"
                raise SocialLensError(ErrorCode.CAPTCHA_REQUIRED)
            result = {"items": [{"id": "c", "author": {"id": "u"}, "content": "能讲讲字幕导出吗？"}]}
        return SimpleNamespace(id="offline", result=result)

    monkeypatch.setattr(app.state.sl.tasks, "run", run)
    r = client.post("/api/v1/research/topics", json={
        "keyword": "视频剪辑", "platforms": platforms, "posts_per_platform": 2, "limit": 30, "max_pages": 1,
    })
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["source"] == "search"
    groups = {g["platform"]: g for g in data["results"]}
    assert list(groups) == list(dict.fromkeys(platforms))
    assert len([a for a in calls if a[1] == "search_posts"]) == len(groups)
    assert "private" not in r.text
    assert len(groups["bilibili"]["reports"]) == 2
    assert groups["youtube"]["reports"][0]["collect"]["count_comparison"] == "below_reported"
    shared = data["themes"][0]
    assert shared["label"] == "字幕导出" and set(shared["platforms"]) == {"youtube", "bilibili"}
    assert shared["posts"] == 4 and shared["roots"] == 4 and "accounts" not in shared
    assert {(s["platform"], s["post_id"]) for s in shared["sources"]} == {
        (p, q) for p in ("youtube", "bilibili") for q in ("p", "q")
    }
    if "douyin" in groups:
        assert groups["douyin"]["error"] == "not_logged_in"
        assert groups["xiaohongshu"]["error"] == "captcha_required"
        assert len([a for a in calls if a[:2] == ("xiaohongshu", "get_comments")]) == 1
