"""Parser tests against recorded 抖音 payloads (scripts/sample_douyin.py). Missing fixtures skip."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sociallens.platforms.bilibili.cursor import encode_cursor
from sociallens.platforms.douyin import DouyinAdapter, parsers

FIXTURES = Path(__file__).parent / "fixtures" / "douyin"


def load(name: str):
    path = FIXTURES / f"{name}.json"
    if not path.exists():
        pytest.skip(f"fixture {name} not recorded yet (run scripts/sample_douyin.py)")
    return json.loads(path.read_text(encoding="utf-8"))


def _first_existing(*names: str):
    for n in names:
        if (FIXTURES / f"{n}.json").exists():
            return load(n)
    pytest.skip(f"none of {names} recorded")


def test_search_posts():
    out = parsers.parse_search_posts(_first_existing("search_posts", "search_posts_page2"))
    assert out["items"]
    p = out["items"][0]
    assert p["platform"] == "douyin" and p["id"].isdigit()
    assert p["url"] == f"https://www.douyin.com/video/{p['id']}"
    assert p["author"]["id"].startswith("MS4wLjAB") and p["author"]["name"]
    assert p["metrics"]["likes"] is not None and p["metrics"]["comments"] is not None
    assert p["publish_time"] and p["cover_url"]
    vids = [m for m in p["media"] if m["type"] == "video"]
    assert vids and vids[0]["url"].startswith("https://") and vids[0]["headers"]["Referer"]
    assert len({i["id"] for i in out["items"]}) == len(out["items"])


def test_search_users():
    out = parsers.parse_search_users(load("search_users"))
    assert out["items"]
    u = out["items"][0]
    assert u["id"].startswith("MS4wLjAB") and u["name"] and u["avatar_url"]
    assert u["metrics"]["followers"] is not None
    assert u["bio"] is not None


def test_get_post():
    post = parsers.parse_get_post(load("get_post"))
    assert post["id"] and post["author"]["id"] and post["media"]


def test_get_comments():
    out = parsers.parse_get_comments(load("get_comments"))
    assert out["items"]
    c = out["items"][0]
    assert c["post_id"] and c["content"] and c["author"]["name"] and c["publish_time"]


def test_get_user():
    u = parsers.parse_get_user(load("get_user"))
    assert u["id"] and u["name"] and u["metrics"]["followers"] is not None


def test_get_user_posts():
    out = parsers.parse_get_user_posts(load("get_user_posts"))
    assert out["items"] and out["items"][0]["id"]


def test_get_feed():
    out = parsers.parse_get_feed(load("get_feed"))
    assert out["items"] and out["items"][0]["author"]["name"]


def test_build_params():
    a = DouyinAdapter()
    p = a.build_params("search_posts", {"keyword": "露营"})
    assert p["_strategy"] == "navigate" and p["url"].startswith("https://www.douyin.com/jingxuan/search/") and p["url"].endswith("?type=video")
    p = a.build_params("get_post", {"id": "123"})
    assert p["url"] == "https://www.douyin.com/video/123" and not p["keep_tab"]
    p = a.build_params("get_user_posts", {"id": "MS4w", "cursor": encode_cursor({"tab": 7})})
    assert p == {"_strategy": "call", "_tab": 7, "more": True}


def test_contract_core_parsers():
    aw_video = {
        "aweme_id": "74001",
        "desc": "vid",
        "create_time": 1760000000,
        "author": {"sec_uid": "MS4wLjABv1", "nickname": "Creator"},
        "statistics": {"digg_count": 10, "comment_count": 2, "share_count": 1, "collect_count": 3, "play_count": 500},
        "text_extra": [{"hashtag_name": "ai"}],
        "video": {"play_addr": {"url_list": ["https://v/1.mp4"], "width": 720, "height": 1280}, "cover": {"url_list": ["https://i/c.jpg"]}, "duration": 12000},
    }
    aw_img = {
        "aweme_id": "74002",
        "desc": "img",
        "create_time": 1760000010,
        "author": {"sec_uid": "MS4wLjABv2", "nickname": "Author2"},
        "statistics": {"digg_count": 5},
        "images": [{"url_list": ["https://i/p1.jpg"], "width": 1000, "height": 1000}],
    }
    sp = parsers.parse_search_posts({
        "url": "https://www.douyin.com/aweme/v1/web/general/search/single/",
        "_tab": 1,
        "body": {"status_code": 0, "has_more": 1, "data": [{"aweme_info": aw_video}, {"aweme_list": [aw_video, aw_img]}]},
    })
    assert [p["id"] for p in sp["items"]] == ["74001", "74002"]
    assert sp["items"][0]["type"] == "video" and sp["items"][1]["type"] == "image" and sp["cursor"]

    su = parsers.parse_search_users({
        "url": "https://www.douyin.com/aweme/v1/web/discover/search/",
        "_tab": 2,
        "body": {"has_more": 0, "user_list": [{"user_info": {"sec_uid": "MS4wLjABu1", "nickname": "U1", "follower_count": 99, "signature": "hi"}}]},
    })
    assert su["items"][0]["id"] == "MS4wLjABu1" and su["items"][0]["bio"] == "hi" and su["cursor"] is None

    post = parsers.parse_get_post({"url": "https://www.douyin.com/aweme/v1/web/aweme/detail/", "body": {"status_code": 0, "aweme_detail": aw_video}})
    assert post["id"] == "74001" and post["tags"] == ["ai"]

    user = parsers.parse_get_user({"user": {"user": {"secUid": "MS4wLjABu9", "nickname": "N", "followerCount": 1200, "awemeCount": 15, "desc": "bio"}}})
    assert user["id"] == "MS4wLjABu9" and user["metrics"]["followers"] == 1200 and user["metrics"]["posts"] == 15

    feed = parsers.parse_get_feed({"url": "https://www.douyin.com/feed", "_tab": 3, "body": {"status_code": 0, "has_more": 1, "aweme_list": [aw_video]}})
    up = parsers.parse_get_user_posts({"url": "https://www.douyin.com/post", "_tab": 3, "body": {"status_code": 0, "has_more": 0, "aweme_list": [aw_img]}})
    assert feed["items"][0]["id"] == "74001" and up["items"][0]["id"] == "74002"

    comments = parsers.parse_get_comments({
        "url": "https://www.douyin.com/aweme/v1/web/comment/list/",
        "_tab": 4,
        "body": {
            "status_code": 0,
            "has_more": 1,
            "total": 20,
            "comments": [
                {
                    "cid": "c1",
                    "aweme_id": "74001",
                    "text": "root",
                    "digg_count": 8,
                    "create_time": 1760000000,
                    "user": {"sec_uid": "MS4wLjABc1", "nickname": "C1"},
                    "reply_comment": [{"cid": "c2", "aweme_id": "74001", "text": "sub", "digg_count": 1, "create_time": 1760000005, "user": {"sec_uid": "MS4wLjABc2", "nickname": "C2"}}],
                }
            ],
        },
    })
    assert len(comments["items"]) == 2 and comments["items"][1]["parent_id"] == "c1" and comments["total"] == 20

    replies = parsers.parse_get_replies({
        "url": "https://www.douyin.com/aweme/v1/web/comment/list/reply/",
        "_tab": 5,
        "_comment_id": "c1",
        "_snippet": "root",
        "_page": 2,
        "body": {"status_code": 0, "has_more": 1, "comments": [{"cid": "c3", "aweme_id": "74001", "text": "sub2", "digg_count": 2, "create_time": 1760000009, "user": {"sec_uid": "MS4wLjABc3", "nickname": "C3"}}]},
    })
    assert replies["items"][0]["parent_id"] == "c1" and replies["cursor"]

    tr = parsers.parse_get_trending({
        "url": "https://www.douyin.com/aweme/v1/web/hot/search/list/",
        "body": {"data": {"word_list": [{"position": 1, "word": "热点话题", "hot_value": 123456, "label": 3}]}},
    })
    assert tr["kind"] == "topics" and tr["items"][0]["title"] == "热点话题" and tr["items"][0]["category"] == "热"
