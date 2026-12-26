"""Parser tests against recorded 小红书 payloads (scripts/sample_xiaohongshu.py). Missing fixtures skip."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from sociallens.platforms.bilibili.cursor import decode_cursor, encode_cursor
from sociallens.platforms.xiaohongshu import XiaohongshuAdapter, parsers

FIXTURES = Path(__file__).parent / "fixtures" / "xiaohongshu"


def load(name: str):
    path = FIXTURES / f"{name}.json"
    if not path.exists():
        pytest.skip(f"fixture {name} not recorded yet (run scripts/sample_xiaohongshu.py)")
    return json.loads(path.read_text(encoding="utf-8"))


def test_search_posts():
    out = parsers.parse_search_posts(load("search_posts"))
    assert out["items"]
    p = out["items"][0]
    assert p["platform"] == "xiaohongshu" and p["type"] in ("image", "video")
    assert p["title"] and p["author"]["id"] and p["author"]["name"]
    assert p["url"].startswith("https://www.xiaohongshu.com/explore/")
    assert "xsec_token=" in p["url"]
    assert p["cover_url"].startswith("http")
    assert p["metrics"]["likes"] is not None and p["metrics"]["comments"] is not None
    assert p["raw"]["xsec_token"]


def _search_capture(*cards, at="2026-12-13T16:47:31+08:00"):
    items = [{"id": str(i), "note_card": card} for i, card in enumerate(cards)]
    return {
        "url": "https://www.xiaohongshu.com/search/notes",
        "ts": int(datetime.fromisoformat(at).timestamp() * 1000),
        "body": {"data": {"items": items, "has_more": True}},
        "_tab": 17,
    }


def _tag(text):
    return {"type": "publish_time", "text": text}


def test_search_dates_live_shapes_and_timestamp_priority():
    capture = _search_capture(
        {"time": 1797151651473, "corner_tag_info": [_tag("11-01")]},
        {"corner_tag_info": [{"type": "other", "text": "01-02"}, _tag("11-25")]},
        {"cornerTagInfo": [_tag("2025-12-21")]},
        {"time": 0, "corner_tag_info": [None, _tag("2天前")]},
    )
    result = parsers.parse_search_posts(capture)
    rows = result["items"]
    assert [r["publish_time"] for r in rows] == [
        "2026-12-13T08:47:31+00:00", "2026-11-25", "2025-12-21", "2026-12-11",
    ]
    assert decode_cursor(result["cursor"])["tab"] == 17
    assert "published_text" not in rows[0]["raw"]
    assert rows[1]["raw"]["publish_time_precision"] == "estimated_day"
    assert rows[2]["raw"]["publish_time_precision"] == "day"
    assert rows[3]["raw"]["published_text"] == "2天前"
    assert rows[3]["raw"]["publish_time_source"] == "corner_tag"


@pytest.mark.parametrize(("label", "day"), [
    ("12-31", "2025-12-31"), ("01-01", "2026-01-01"), ("昨天", "2025-12-31"),
    ("2小时前", "2025-12-31"), ("5分钟前", "2025-12-31"), ("刚刚", "2026-01-01"),
    ("2024-02-29", "2024-02-29"), ("2025-02-29", None), ("02-30", None),
    ("2027-01-01", None), ("更新于 12-10", None), (None, None), ("50000000天前", None),
])
def test_search_dates_use_capture_time_in_china(label, day):
    capture = _search_capture({"corner_tag_info": [_tag(label)]}, at="2025-12-31T16:03:00Z")
    assert parsers.parse_search_posts(capture)["items"][0]["publish_time"] == day


def test_search_dates_replay_without_capture_time_never_uses_todays_date():
    capture = _search_capture(*({"corner_tag_info": [_tag(t)]} for t in ["2024-02-29", "11-01", "2天前"]))
    for raw in [capture["body"], dict(capture, ts="invalid")]:
        assert [r["publish_time"] for r in parsers.parse_search_posts(raw)["items"]] == [
            "2024-02-29", None, None,
        ]


def test_search_date_fallback_joins_on_id_only():
    capture = _search_capture(
        {"corner_tag_info": [_tag("11-01")]}, {}, {"time": 10**40}, {"corner_tag_info": "bad"},
    )
    capture["_date_labels"] = {"2": "5天前", "0": "11-03", "outside": "11-04", "3": "bad"}
    rows = parsers.parse_search_posts(capture)["items"]
    assert [r["publish_time"] for r in rows] == ["2026-11-01", None, "2026-12-08", None]
    assert rows[2]["raw"]["publish_time_source"] == "dom"
    assert rows[2]["raw"]["publish_time_precision"] == "estimated_day"


def test_get_feed_ssr():
    out = parsers.parse_get_feed(load("get_feed"))
    assert out["items"]
    p = out["items"][0]
    assert p["id"] and p["author"]["name"] and p["cover_url"]
    assert p["metrics"]["likes"] is not None


def test_get_post():
    post = parsers.parse_get_post(load("get_post"))
    assert post["id"] and post["title"] is not None and post["author"]["id"]
    assert post["media"] and post["publish_time"]


def test_get_comments():
    out = parsers.parse_get_comments(load("get_comments"))
    assert out["items"]
    c = out["items"][0]
    assert c["post_id"] and c["content"] and c["author"]["name"] and c["publish_time"]


def test_get_user():
    u = parsers.parse_get_user(load("get_user"))
    assert u["id"] and u["name"]
    assert u["metrics"]["followers"] is not None


def test_get_user_posts():
    out = parsers.parse_get_user_posts(load("get_user_posts"))
    assert out["items"] and out["items"][0]["id"]


def test_build_params_first_page_navigates():
    a = XiaohongshuAdapter()
    p = a.build_params("search_posts", {"keyword": "露营"})
    assert p["_strategy"] == "navigate" and "search_result?keyword=" in p["url"] and p["page_action"] == "search_posts" and p["keep_tab"]
    p = a.build_params("get_post", {"id": "abc", "xsec_token": "T"})
    assert p["url"] == "https://www.xiaohongshu.com/explore/abc?xsec_token=T&xsec_source=pc_search" and not p["keep_tab"]


def test_build_params_cursor_continues_in_tab():
    a = XiaohongshuAdapter()
    p = a.build_params("search_posts", {"keyword": "x", "cursor": encode_cursor({"tab": 42})})
    assert p == {"_strategy": "call", "_tab": 42, "more": True}
    assert decode_cursor(encode_cursor({"tab": 42})) == {"tab": 42}


def test_generic_actions_pass_through():
    a = XiaohongshuAdapter()
    assert a.build_params("read_global", {"path": "x", "_tab": 1}) == {"path": "x", "_tab": 1}


def test_second_pages_from_api_captures():
    c2 = parsers.parse_get_comments(load("get_comments_page2"))
    assert c2["items"] and c2["items"][0]["post_id"]
    f2 = parsers.parse_get_feed(load("get_feed_page2"))
    assert f2["items"] and f2["items"][0]["metrics"]["likes"] is not None
    n2 = parsers.parse_get_user_posts(load("get_user_posts_page2"))
    assert n2["items"] and n2["items"][0]["publish_time"]
    s2 = parsers.parse_search_posts(load("search_posts_page2"))
    assert s2["items"]


def test_search_users():
    out = parsers.parse_search_users(load("search_users"))
    assert len(out["items"]) == 15 and out["cursor"]
    u = out["items"][0]
    assert u["id"] and u["name"] and u["avatar_url"] and u["metrics"]["followers"] and u["metrics"]["posts"]
    assert "xsec_token=" in u["url"] and u["raw"]["xsec_token"]
    p2 = parsers.parse_search_users(load("search_users_page2"))
    assert p2["items"] and not ({x["id"] for x in p2["items"]} & {x["id"] for x in out["items"]})


def test_contract_core_parsers():
    users = parsers.parse_search_users({
        "url": "https://www.xiaohongshu.com/api/sns/web/v1/search/usersearch",
        "_tab": 1,
        "body": {
            "data": {
                "has_more": True,
                "users": [
                    {"id": "u1", "name": "Alice", "image": "https://img/a.jpg", "fans": "2.5万", "note_count": 12, "sub_title": "bio", "xsec_token": "tok1", "red_id": "1001"}
                ],
            }
        },
    })
    assert users["items"][0]["metrics"]["followers"] == 25000 and "xsec_token=tok1" in users["items"][0]["url"] and users["cursor"]

    feed = parsers.parse_get_feed({
        "ssr": True,
        "_tab": 2,
        "feeds": [
            {"id": "n1", "xsec_token": "t1", "note_card": {"type": "normal", "display_title": "Feed", "user": {"user_id": "u1", "nickname": "A"}, "interact_info": {"liked_count": "12"}}},
            {"id": "n2", "ignore": True, "note_card": {}},
        ],
    })
    assert len(feed["items"]) == 1 and feed["items"][0]["id"] == "n1" and feed["cursor"]

    video_post = parsers.parse_get_post({
        "note_id": "n_vid",
        "detail": {
            "note": {
                "noteId": "n_vid",
                "type": "video",
                "title": "Video Note",
                "desc": "desc",
                "xsecToken": "vt",
                "time": 1760000000000,
                "user": {"userId": "u1", "nickname": "A"},
                "interactInfo": {"likedCount": "10", "commentCount": "2", "shareCount": "1", "collectedCount": "3"},
                "tagList": [{"name": "camping"}],
                "video": {"media": {"stream": {"h264": [{"masterUrl": "https://v/a.mp4", "width": 720, "height": 1280, "duration": 10000}]}}},
            }
        },
    })
    assert video_post["type"] == "video" and video_post["media"][0]["url"] == "https://v/a.mp4" and video_post["tags"] == ["camping"]

    img_post = parsers.parse_get_post({
        "note_id": "n_img",
        "detail": {
            "note": {
                "noteId": "n_img",
                "type": "normal",
                "title": "Img Note",
                "desc": "body",
                "imageList": [{"urlDefault": "https://i/1.jpg", "width": 800, "height": 600}],
            }
        },
    })
    assert img_post["type"] == "image" and img_post["cover_url"] == "https://i/1.jpg"

    comments = parsers.parse_get_comments({
        "url": "https://www.xiaohongshu.com/api/sns/web/v2/comment/page?note_id=n1",
        "_tab": 3,
        "body": {
            "code": 0,
            "data": {
                "has_more": False,
                "comments": [
                    {
                        "id": "c1",
                        "content": "top",
                        "like_count": "5",
                        "create_time": 1760000000000,
                        "user_info": {"user_id": "u2", "nickname": "Bob"},
                        "sub_comments": [{"id": "c2", "content": "reply", "like_count": "1", "create_time": 1760000005000, "user_info": {"user_id": "u3", "nickname": "C"}}],
                    }
                ],
            },
        },
    })
    assert len(comments["items"]) == 2 and comments["items"][1]["parent_id"] == "c1" and comments["cursor"] is None

    user = parsers.parse_get_user({
        "href": "https://www.xiaohongshu.com/user/profile/u99?xsec_token=x",
        "user": {"basicInfo": {"nickname": "Neo", "redId": "r9", "desc": "hi", "imageb": "https://img/u.jpg"}, "interactions": [{"type": "fans", "count": "1.5万"}, {"type": "follows", "count": "10"}]},
    })
    assert user["id"] == "u99" and user["metrics"]["followers"] == 15000 and user["metrics"]["following"] == 10

    up = parsers.parse_get_user_posts({
        "url": "https://www.xiaohongshu.com/api/sns/web/v1/user_posted",
        "_tab": 4,
        "body": {"data": {"has_more": True, "notes": [{"note_id": "p1", "xsec_token": "t", "display_title": "T", "type": "normal", "interact_info": {"liked_count": "3"}, "cover": {"url_default": "https://i/c.jpg"}}]}},
    })
    assert up["items"][0]["id"] == "p1" and up["cursor"]

    rep = parsers.parse_get_replies({
        "url": "https://www.xiaohongshu.com/api/sns/web/v2/comment/sub/page?note_id=n1&root_comment_id=c1",
        "_tab": 5,
        "_snippet": "top",
        "_page": 2,
        "body": {"data": {"has_more": True, "comments": [{"id": "c3", "content": "sub", "like_count": "0", "create_time": 1760000010000, "user_info": {"user_id": "u4", "nickname": "D"}}]}},
    })
    assert rep["items"][0]["parent_id"] == "c1" and decode_cursor(rep["cursor"])["snippet"] == "top"

    tr = parsers.parse_get_trending({
        "url": "https://www.xiaohongshu.com/api/sns/web/v1/search/trending/query",
        "body": {"data": {"queries": [{"title": "露营装备", "desc": "热搜", "score": "100"}]}},
    })
    assert tr["kind"] == "topics" and tr["items"][0]["title"] == "露营装备" and tr["items"][0]["heat"] == 100
