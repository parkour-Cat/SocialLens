"""Verify scrub_fixtures.py covers the core platforms, leaks no personal fields, and keeps payloads parseable."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from sociallens.platforms.douyin import parsers as dp
from sociallens.platforms.x import parsers as xp
from sociallens.platforms.xiaohongshu import parsers as hp
from sociallens.platforms.youtube import parsers as yp
from sociallens.platforms.zhihu import parsers as zp
from test_fixture_hygiene import CREDENTIALS

SCRUB = Path(__file__).resolve().parent.parent.parent / "scripts" / "scrub_fixtures.py"


def _load_scrub():
    spec = importlib.util.spec_from_file_location("scrub_fixtures", SCRUB)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.modules.pop(spec.name, None)


def _scrub(mod, platform: str, payload: dict) -> tuple[dict, str]:
    s = mod.Scrubber(mod.RULES[platform])
    s.collect(payload)
    s.freeze()
    rewritten = s.rewrite(payload)
    dumped = json.dumps(rewritten, ensure_ascii=False, indent=2)
    assert s.leaks(dumped) == []
    assert not CREDENTIALS.search(dumped), CREDENTIALS.findall(dumped)
    return rewritten, dumped


def test_core_platforms_have_scrub_rules():
    mod = _load_scrub()
    assert {"bilibili", "xiaohongshu", "douyin", "youtube", "x", "zhihu"} <= set(mod.RULES)


def test_structure_export_uses_no_recorded_values_or_dynamic_keys():
    mod = _load_scrub()
    private = {"data": {"author": {"name": "Private User", "id": 12345678},
                        "private-user-key": "sensitive text", "url": "https://example.org/private?key=abc",
                        "cookie": "sensitive text", "comments": [{"text": "private"}] * 30}}
    shape = mod.structure(private)
    assert shape["data"]["author"]["id"] == "int"
    assert shape["data"]["comments"] == [{"text": "str"}]
    assert not any(s in json.dumps(shape).lower() for s in ("private", "12345678", "cookie", "sensitive", "abc"))


def test_scrub_stages_output_without_removing_other_files(tmp_path, monkeypatch):
    mod = _load_scrub()
    monkeypatch.setattr(mod, "RAW", tmp_path / "raw")
    monkeypatch.setattr(mod, "OUT", tmp_path / "review")
    source, dest = mod.RAW / "bilibili", mod.OUT / "bilibili"
    source.mkdir(parents=True)
    dest.mkdir(parents=True)
    (dest / "keep.json").write_text("untouched")
    (source / "get_user.json").write_text('{"mid":123456789, "uname":"Example", "cookie":"secret"}')
    monkeypatch.setattr(sys, "argv", ["scrub_fixtures.py", "bilibili"])
    mod.main()
    result = (dest / "get_user.json").read_text(encoding="utf-8")
    assert (dest / "keep.json").read_text() == "untouched"
    assert not any(s in result for s in ("Example", "cookie", "secret", "123456789"))
    (source / "get_user.json").write_text('{"unmapped":"Bearer secret"}')
    with pytest.raises(SystemExit, match="refusing"):
        mod.main()
    assert (dest / "get_user.json").read_text(encoding="utf-8") == result


def test_scrub_removes_telemetry_and_rewrites_numeric_id_copies():
    mod = _load_scrub()
    payload = {"user": {"uid": "123456789"}, "other": [123456789, 1, True]}
    result, _ = _scrub(mod, "douyin", payload)
    assert result["other"] == [int(result["user"]["uid"]), 1, True]
    payload = {"feedbackToken": "secret", "clickTrackingParams": "private",
               "continuationCommand": {"token": "real-continuation"}}
    result, dumped = _scrub(mod, "youtube", payload)
    assert result["continuationCommand"]["token"]
    assert not any(t in dumped for t in ("secret", "private", "real-continuation"))


def test_scrub_bilibili_roundtrip():
    mod = _load_scrub()
    raw = {
        "mid": 987654321,
        "uname": "真实UP主",
        "face": "https://i2.hdslb.com/bfs/face/real_avatar.jpg",
        "sign": "我的真实签名",
        "content": {"message": "这是一条真实评论，联系 987654321"},
        "at_name_to_mid": {"真实UP主": 987654321},
        "sex": "男",
    }
    out, dumped = _scrub(mod, "bilibili", raw)
    for secret in ("987654321", "真实UP主", "real_avatar.jpg", "我的真实签名", "这是一条真实评论"):
        assert secret not in dumped
    assert out["sex"] == "保密" and out["sign"] == ""


def test_scrub_xiaohongshu_preserves_parser_shape():
    mod = _load_scrub()
    raw = {
        "url": "https://www.xiaohongshu.com/api/sns/web/v1/search/notes",
        "_tab": 3,
        "body": {
            "code": 0,
            "data": {
                "has_more": True,
                "items": [
                    {
                        "id": "65f1a2b3c4d5e6f708091011",
                        "xsec_token": "ABcRealXsecToken9988",
                        "note_card": {
                            "type": "normal",
                            "display_title": "真实露营体验笔记",
                            "user": {
                                "user_id": "5f4e3d2c1b0a998877665544",
                                "nickname": "小红薯张三",
                                "avatar": "https://sns-avatar-qc.xhscdn.com/avatar/real_xhs.jpg",
                            },
                            "cover": {"url_default": "https://sns-img.xhscdn.com/cover.jpg"},
                            "interact_info": {"liked_count": "1.2万", "comment_count": "34"},
                            "time": 1760000000000,
                        },
                    }
                ],
            },
        },
    }
    out, dumped = _scrub(mod, "xiaohongshu", raw)
    for secret in ("5f4e3d2c1b0a998877665544", "小红薯张三", "real_xhs.jpg", "真实露营体验笔记", "ABcRealXsecToken9988"):
        assert secret not in dumped
    parsed = hp.parse_search_posts(out)
    assert len(parsed["items"]) == 1
    post = parsed["items"][0]
    assert "xsec_token=scrubbed_token_" in post["url"]
    assert post["author"]["id"] and post["metrics"]["likes"] == 12000


def test_scrub_douyin_preserves_sec_uid_prefix():
    mod = _load_scrub()
    raw = {
        "url": "https://www.douyin.com/aweme/v1/web/general/search/single/",
        "_tab": 5,
        "body": {
            "status_code": 0,
            "has_more": 1,
            "data": [
                {
                    "aweme_info": {
                        "aweme_id": "7412345678901234567",
                        "desc": "真实抖音视频文案",
                        "create_time": 1760000000,
                        "author": {
                            "uid": "88776655443",
                            "sec_uid": "MS4wLjABAAAArealSecUidValue12345",
                            "nickname": "抖音创作者甲",
                            "unique_id": "real_dy_handle",
                            "signature": "真实个性签名",
                            "avatar_larger": {"url_list": ["https://p3-pc.douyinpic.com/aweme/real_dy.jpeg"]},
                        },
                        "statistics": {"digg_count": 42, "comment_count": 3},
                        "video": {
                            "play_addr": {"url_list": ["https://v26-web.douyinvod.com/v.mp4"], "width": 720, "height": 1280},
                            "cover": {"url_list": ["https://p3-pc.douyinpic.com/cover.jpeg"]},
                            "duration": 15000,
                        },
                    }
                }
            ],
        },
    }
    out, dumped = _scrub(mod, "douyin", raw)
    for secret in ("88776655443", "MS4wLjABAAAArealSecUidValue12345", "抖音创作者甲", "real_dy_handle", "真实个性签名", "real_dy.jpeg", "真实抖音视频文案"):
        assert secret not in dumped
    post = dp.parse_search_posts(out)["items"][0]
    assert post["author"]["id"].startswith("MS4wLjAB")
    assert post["metrics"]["likes"] == 42


def test_scrub_youtube_preserves_uc_prefix():
    mod = _load_scrub()
    raw = {
        "ssr": True,
        "_tab": 2,
        "data": {
            "contents": [
                {
                    "videoRenderer": {
                        "videoId": "abcDEF12345",
                        "title": {"simpleText": "Sample Tech Video"},
                        "ownerText": {
                            "runs": [
                                {
                                    "text": "RealChannel",
                                    "navigationEndpoint": {"browseEndpoint": {"browseId": "UCRealChannelId123456", "canonicalBaseUrl": "/@real"}},
                                }
                            ]
                        },
                        "viewCountText": {"simpleText": "12,345 views"},
                        "publishedTimeText": {"simpleText": "2 days ago"},
                        "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/vi/abc/hqdefault.jpg", "width": 480}]},
                        "avatar": {"thumbnails": [{"url": "https://yt3.ggpht.com/real_yt_avatar.jpg", "width": 88}]},
                    }
                }
            ]
        },
    }
    out, dumped = _scrub(mod, "youtube", raw)
    for secret in ("UCRealChannelId123456", "real_yt_avatar.jpg"):
        assert secret not in dumped
    v = yp.parse_search_posts(out)["items"][0]
    assert v["author"]["id"].startswith("UC")
    assert v["metrics"]["views"] == 12345


def test_scrub_x_preserves_digit_ids_and_scrubs_handle():
    mod = _load_scrub()
    raw = {
        "url": "https://x.com/i/api/graphql/abc/SearchTimeline",
        "_tab": 8,
        "body": {
            "data": {
                "instructions": [
                    {
                        "__typename": "Tweet",
                        "rest_id": "1888123456789012345",
                        "core": {
                            "user_results": {
                                "result": {
                                    "__typename": "User",
                                    "rest_id": "9988776655",
                                    "core": {"name": "RealTwitterName", "screen_name": "real_x_handle"},
                                    "avatar": {"image_url": "https://pbs.twimg.com/profile_images/real_x_normal.jpg"},
                                    "profile_bio": {"description": "Real private bio"},
                                }
                            }
                        },
                        "legacy": {
                            "id_str": "1888123456789012345",
                            "full_text": "Hello from real_x_handle and RealTwitterName",
                            "favorite_count": 77,
                            "reply_count": 5,
                            "created_at": "Mon Sep 07 08:54:47 +0000 2026",
                        },
                    }
                ]
            }
        },
    }
    out, dumped = _scrub(mod, "x", raw)
    for secret in ("1888123456789012345", "9988776655", "RealTwitterName", "real_x_handle", "real_x_normal.jpg", "Real private bio"):
        assert secret not in dumped
    t = xp.parse_search_posts(out)["items"][0]
    assert t["id"].isdigit() and t["author"]["id"] != "real_x_handle"
    assert t["metrics"]["likes"] == 77


def test_scrub_zhihu_preserves_avatar_template_and_parseable_shape():
    mod = _load_scrub()
    raw = {
        "url": "https://www.zhihu.com/api/v4/search_v3",
        "_tab": 4,
        "body": {
            "paging": {"is_end": False},
            "data": [
                {
                    "type": "search_result",
                    "object": {
                        "type": "answer",
                        "id": 123456,
                        "content": "<p>真实知乎回答正文</p>",
                        "excerpt": "真实摘要",
                        "voteup_count": 88,
                        "comment_count": 9,
                        "created_time": 1760000000,
                        "question": {"id": 654321, "title": "测试问题"},
                        "author": {
                            "url_token": "real-zhihu-author",
                            "name": "知乎答主乙",
                            "headline": "真实头衔",
                            "avatar_url_template": "https://picx.zhimg.com/v2-realzhihu_{size}.jpg",
                            "follower_count": 1000,
                        },
                    },
                }
            ],
        },
    }
    out, dumped = _scrub(mod, "zhihu", raw)
    for secret in ("real-zhihu-author", "知乎答主乙", "真实头衔", "realzhihu", "真实知乎回答正文", "真实摘要"):
        assert secret not in dumped
    p = zp.parse_search_posts(out)["items"][0]
    assert p["id"] == "answer:123456"
    assert "{size}" not in p["author"]["avatar_url"]
    assert p["author"]["id"] != "real-zhihu-author"
