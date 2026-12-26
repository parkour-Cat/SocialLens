"""知乎 / TikTok parser tests on fixtures recorded through the user's Chrome (skip when missing)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sociallens.platforms.tiktok import parsers as tp
from sociallens.platforms.zhihu import parsers as zp

FIX = Path(__file__).parent / "fixtures"


def load(platform: str, name: str):
    path = FIX / platform / f"{name}.json"
    if not path.exists():
        pytest.skip(f"fixture {platform}/{name} not recorded yet")
    return json.loads(path.read_text(encoding="utf-8"))


# ---- 知乎 ---------------------------------------------------------------------------------


def test_zhihu_search_posts_two_pages():
    p1 = zp.parse_search_posts(load("zhihu", "search_posts"))
    p2 = zp.parse_search_posts(load("zhihu", "search_posts_page2"))
    assert len(p1["items"]) >= 10 and p1["cursor"] and p2["items"]
    a = p1["items"][0]
    assert a["id"].split(":")[0] in ("answer", "article", "question") and a["title"] and a["content"] and a["url"].startswith("https://")
    assert a["author"] and a["author"]["id"] and a["publish_time"]
    assert not ({i["id"] for i in p2["items"]} & {i["id"] for i in p1["items"]})


def test_zhihu_search_users_strips_highlight():
    out = zp.parse_search_users(load("zhihu", "search_users"))
    assert out["items"] and all("<em>" not in (u["name"] or "") for u in out["items"])
    assert out["items"][0]["url"].startswith("https://www.zhihu.com/people/") and out["items"][0]["metrics"]["followers"] is not None


def test_zhihu_post_user_from_ssr():
    p = zp.parse_get_post(load("zhihu", "get_post"))
    assert p["id"].startswith("answer:") and p["title"] and p["content"] and p["metrics"]["likes"] and p["metrics"]["comments"] and p["author"]["name"]
    u = zp.parse_get_user(load("zhihu", "get_user"))
    assert u["id"] and u["name"] and u["metrics"]["followers"] and u["metrics"]["posts"]


def test_zhihu_user_posts_feed_hot():
    up = zp.parse_get_user_posts(load("zhihu", "get_user_posts"))
    assert len(up["items"]) == 20 and up["cursor"] and up["items"][0]["id"].startswith("answer:")
    f = zp.parse_get_feed(load("zhihu", "get_feed"))
    assert f["items"] and all(i["id"].split(":")[0] in ("answer", "article", "question") for i in f["items"])
    t = zp.parse_get_trending(load("zhihu", "get_trending"))
    assert t["kind"] == "topics" and len(t["items"]) == 30 and t["items"][0]["title"] and t["items"][0]["heat"] and t["items"][0]["url"]


def test_zhihu_comments_and_replies():
    c = zp.parse_get_comments(load("zhihu", "get_comments"))
    assert c["items"] and c["items"][0]["content"] and c["items"][0]["author"]["name"]
    r = zp.parse_get_replies(load("zhihu", "get_replies"))
    assert r["items"] and r["items"][0]["parent_id"]
    o = zp.parse_get_replies(load("zhihu", "get_replies_overflow"))  # child_comment endpoint captured after expanding
    assert len(o["items"]) >= 10 and all(x["parent_id"] == "10447510852" for x in o["items"]) and o["cursor"]


# ---- TikTok ------------------------------------------------------------------------------


def test_tiktok_lists():
    s = tp.parse_search_posts(load("tiktok", "search_posts"))
    assert s["items"] and s["cursor"]
    v = s["items"][0]
    assert v["id"].isdigit() and v["author"]["id"] and v["url"] == f"https://www.tiktok.com/@{v['author']['id']}/video/{v['id']}"
    assert v["metrics"]["likes"] is not None and v["publish_time"] and v["media"] and v["media"][0]["extra"]["cookie_bound"]
    assert len(tp.parse_get_feed(load("tiktok", "get_feed"))["items"]) >= 5
    t = tp.parse_get_trending(load("tiktok", "get_trending"))
    assert t["kind"] == "posts" and t["items"]
    up = tp.parse_get_user_posts(load("tiktok", "get_user_posts"))
    assert len(up["items"]) >= 10 and up["cursor"]


def test_tiktok_search_users():
    out = tp.parse_search_users(load("tiktok", "search_users"))
    assert out["items"] and out["items"][0]["id"] and out["items"][0]["url"].startswith("https://www.tiktok.com/@")
    assert out["items"][0]["metrics"]["followers"] is not None


def test_tiktok_post_user_from_ssr():
    p = tp.parse_get_post(load("tiktok", "get_post"))
    assert p["id"].isdigit() and p["author"]["id"] and p["metrics"]["views"] and p["media"]
    u = tp.parse_get_user(load("tiktok", "get_user"))
    assert u["id"] and u["name"] and u["metrics"]["followers"] and u["metrics"]["posts"]


def test_tiktok_comments():
    c = tp.parse_get_comments(load("tiktok", "get_comments"))
    assert c["items"] and c["items"][0]["content"] and c["items"][0]["author"]["id"]


def test_tiktok_replies():
    r = tp.parse_get_replies(load("tiktok", "get_replies"))
    assert r["items"] and all(x["parent_id"] == r["items"][0]["parent_id"] for x in r["items"]) and r["items"][0]["content"]


def test_zhihu_contract_core_parsers():
    ans = {
        "type": "answer",
        "id": 101,
        "content": "<p>Answer body</p>",
        "voteup_count": 50,
        "comment_count": 6,
        "created_time": 1760000000,
        "question": {"id": 900, "title": "<em>Q</em> Title"},
        "author": {"url_token": "alice", "name": "<em>Alice</em>", "headline": "eng", "follower_count": 200, "avatar_url_template": "https://pic/{size}.jpg"},
    }
    art = {"type": "article", "id": 202, "title": "Article", "content": "<p><img src=\"https://pic/a.jpg\">text</p>", "voteup_count": 20, "created": 1760000000, "author": ans["author"]}
    qst = {"type": "question", "id": 303, "title": "Question", "detail": "<p>detail</p>", "answer_count": 12, "follower_count": 300, "visit_count": 9000}

    sp = zp.parse_search_posts({"url": "https://www.zhihu.com/search", "_tab": 1, "body": {"paging": {"is_end": False}, "data": [{"type": "search_result", "object": ans}, {"type": "search_result", "object": art}, {"type": "search_result", "object": qst}]}})
    assert [i["id"] for i in sp["items"]] == ["answer:101", "article:202", "question:303"]
    assert "<em>" not in sp["items"][0]["title"] and "<em>" not in sp["items"][0]["author"]["name"]
    assert sp["items"][1]["type"] == "image" and sp["items"][2]["metrics"]["views"] == 9000

    su = zp.parse_search_users({"url": "https://www.zhihu.com/search", "_tab": 2, "body": {"paging": {"is_end": True}, "data": [{"type": "search_result", "object": {"type": "people", **ans["author"]}}]}})
    assert su["items"][0]["id"] == "alice" and "<em>" not in su["items"][0]["name"] and su["cursor"] is None

    p_ssr = zp.parse_get_post({"href": "https://www.zhihu.com/question/900/answer/101", "text": '{"initialState":{"entities":{"answers":{"101":{"id":101,"content":"<p>hi</p>","voteupCount":15,"commentCount":2,"createdTime":1760000000,"question":{"id":900,"title":"QT"},"author":{"urlToken":"alice","name":"Alice"}}}}}}'})
    assert p_ssr["id"] == "answer:101" and p_ssr["metrics"]["likes"] == 15

    u_ssr = zp.parse_get_user({"href": "https://www.zhihu.com/people/alice", "text": '{"initialState":{"entities":{"users":{"alice":{"urlToken":"alice","name":"Alice","followerCount":88,"answerCount":7}}}}}'})
    assert u_ssr["id"] == "alice" and u_ssr["metrics"]["followers"] == 88 and u_ssr["metrics"]["posts"] == 7

    up = zp.parse_get_user_posts({"url": "https://www.zhihu.com/members/alice/answers", "_tab": 3, "body": {"paging": {"is_end": False}, "data": [ans]}})
    assert up["items"][0]["id"] == "answer:101" and up["cursor"]

    feed = zp.parse_get_feed({"url": "https://www.zhihu.com/topstory", "_tab": 4, "body": {"paging": {"is_end": True}, "data": [{"target": art}]}})
    assert feed["items"][0]["id"] == "article:202"

    tr = zp.parse_get_trending({"text": '{"initialState":{"topstory":{"hotList":[{"cardId":"Q_900","target":{"titleArea":{"text":"Hot Q"},"metricsArea":{"text":"120 万热度"},"excerptArea":{"text":"ex"},"link":{"url":"https://www.zhihu.com/question/900"}},"feedSpecific":{"answerCount":30}}]}}}'})
    assert tr["kind"] == "topics" and tr["items"][0]["heat"] == 1200000

    cm = zp.parse_get_comments({
        "url": "https://www.zhihu.com/api/v4/comment_v5/answers/101/root_comment",
        "_tab": 5,
        "body": {
            "paging": {"is_end": False, "totals": 10},
            "data": [{"id": 1, "content": "<p>root</p>", "like_count": 4, "created_time": 1760000000, "author": {"member": ans["author"]}, "child_comments": [{"id": 2, "content": "<p>child</p>", "like_count": 1, "created_time": 1760000001, "author": {"member": ans["author"]}}]}],
        },
    })
    assert len(cm["items"]) == 2 and cm["items"][1]["parent_id"] == "1" and cm["total"] == 10

    rp = zp.parse_get_replies({
        "url": "https://www.zhihu.com/api/v4/comment_v5/comment/1/child_comment",
        "_tab": 6,
        "_snippet": "root",
        "_page": 2,
        "body": {"paging": {"is_end": False}, "data": [{"id": 3, "content": "<p>sub</p>", "like_count": 0, "created_time": 1760000002, "author": {"member": ans["author"]}}]},
    })
    assert rp["items"][0]["parent_id"] == "1" and rp["cursor"]
