"""Parser tests for X and YouTube fixtures recorded through the user's Chrome. Missing fixtures skip."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sociallens.platforms.x import parsers as xp
from sociallens.platforms.youtube import parsers as yp

FIX = Path(__file__).parent / "fixtures"


def load(platform: str, name: str):
    path = FIX / platform / f"{name}.json"
    if not path.exists():
        pytest.skip(f"fixture {platform}/{name} not recorded yet")
    return json.loads(path.read_text(encoding="utf-8"))


# ---- X ---------------------------------------------------------------------------


def test_x_search_posts():
    out = xp.parse_search_posts(load("x", "search_posts"))
    assert out["items"] and out["cursor"]
    t = out["items"][0]
    assert t["platform"] == "x" and t["id"].isdigit() and t["content"]
    assert t["author"]["id"] and t["author"]["name"] and t["url"].startswith("https://x.com/")
    assert t["publish_time"] and t["metrics"]["likes"] is not None


def test_x_search_users():
    out = xp.parse_search_users(load("x", "search_users"))
    assert out["items"]
    u = out["items"][0]
    assert u["id"] and u["name"] and u["metrics"]["followers"] and u["bio"]


def test_x_get_user():
    u = xp.parse_get_user(load("x", "get_user"))
    assert u["id"] and u["metrics"]["followers"] is not None and u["metrics"]["posts"]


def test_x_get_post_and_comments():
    p = xp.parse_get_post(load("x", "get_post"))
    assert p["id"] and p["content"]
    c = xp.parse_get_comments(load("x", "get_comments"))
    assert isinstance(c["items"], list)


def test_x_feed():
    out = xp.parse_get_feed(load("x", "get_feed"))
    assert len(out["items"]) > 10


def test_x_time():
    assert xp._time("Mon Sep 07 08:54:47 +0000 2026") == "2026-09-07T08:54:47+00:00"


# ---- YouTube ------------------------------------------------------------------------


def test_yt_search_posts():
    out = yp.parse_search_posts(load("youtube", "search_posts"))
    assert out["items"]
    v = out["items"][0]
    assert v["id"] and v["title"] and v["url"] == f"https://www.youtube.com/watch?v={v['id']}"
    assert v["cover_url"] and v["metrics"]["views"]


def test_yt_search_users():
    out = yp.parse_search_users(load("youtube", "search_users"))
    assert out["items"]
    c = out["items"][0]
    assert c["id"].startswith("UC") and c["name"]


def test_yt_get_post():
    p = yp.parse_get_post(load("youtube", "get_post"))
    assert p["id"] and p["title"] and p["author"]["name"] and p["metrics"]["views"] and p["publish_time"]
    assert p["metrics"]["likes"]


def test_yt_get_user():
    u = yp.parse_get_user(load("youtube", "get_user"))
    assert u["id"] and u["name"] and u["bio"]


def test_yt_user_posts_and_feed():
    up = yp.parse_get_user_posts(load("youtube", "get_user_posts"))
    assert up["items"]
    f = yp.parse_get_feed(load("youtube", "get_feed"))
    assert f["items"]


def test_yt_count():
    assert yp._count({"simpleText": "64,347,035次观看"}) == 64347035
    assert yp._count({"simpleText": "269万位订阅者"}) == 2690000
    assert yp._count("1.2M views") == 1200000


def test_yt_comments():
    out = yp.parse_get_comments(load("youtube", "get_comments"))
    assert len(out["items"]) >= 10 and out["cursor"]
    c = out["items"][0]
    assert c["id"] and c["author"]["name"] and c["content"] and c["likes"] is not None
    p2 = yp.parse_get_comments(load("youtube", "get_comments_page2"))
    assert len(p2["items"]) >= 10 and not ({i["id"] for i in p2["items"]} & {i["id"] for i in out["items"]})


def test_x_quoted_tweets_and_links_in_raw():
    out = xp.parse_get_feed(load("x", "get_feed"))
    quoted = [i for i in out["items"] if i["raw"].get("quoted")]
    assert quoted, "the feed fixture holds quote tweets"
    q = quoted[0]["raw"]["quoted"]
    assert q["id"].isdigit() and q["author"] and q["text"] and q["url"].startswith("https://x.com/")
    assert any(i["raw"].get("links") for i in out["items"])


def _mk_tweet(tid: str, screen: str, text: str, **extra):
    return {
        "__typename": "Tweet",
        "rest_id": tid,
        "core": {
            "user_results": {
                "result": {
                    "__typename": "User",
                    "rest_id": "42",
                    "core": {"name": f"Name {screen}", "screen_name": screen},
                    "relationship_counts": {"followers": 100, "following": 10},
                    "tweet_counts": {"tweets": 55},
                    "profile_bio": {"description": "bio"},
                    "avatar": {"image_url": "https://pbs.twimg.com/a_normal.jpg"},
                }
            }
        },
        "legacy": {
            "id_str": tid,
            "full_text": text,
            "favorite_count": 9,
            "reply_count": 2,
            "retweet_count": 3,
            "quote_count": 1,
            "bookmark_count": 4,
            "created_at": "Mon Sep 07 08:54:47 +0000 2026",
            "entities": {"hashtags": [{"text": "dev"}], "urls": [{"expanded_url": "https://example.com", "display_url": "example.com"}]},
            **extra.pop("legacy", {}),
        },
        **extra,
    }


def test_x_contract_core_parsers():
    quoted = _mk_tweet("10002", "bob", "quoted body")
    main = _mk_tweet(
        "10001",
        "alice",
        "hello world",
        views={"count": "500"},
        quoted_status_result={"result": quoted},
        card={"legacy": {"binding_values": [{"key": "title", "value": {"string_value": "Card Title"}}, {"key": "card_url", "value": {"string_value": "https://example.com/a"}}]}},
        legacy={"extended_entities": {"media": [{"type": "photo", "media_url_https": "https://pbs.twimg.com/media/1.jpg", "original_info": {"width": 100, "height": 100}}]}},
    )
    sp = xp.parse_search_posts({"url": "https://x.com/gql", "_tab": 1, "body": {"items": [main, {"cursorType": "Bottom", "value": "cur"}]}})
    assert sp["items"][0]["id"] == "10001" and sp["items"][0]["type"] == "image" and sp["cursor"]
    assert sp["items"][0]["raw"]["quoted"]["id"] == "10002"
    assert sp["items"][0]["raw"]["card"]["title"] == "Card Title"

    su = xp.parse_search_users({"url": "https://x.com/gql", "_tab": 2, "body": {"users": [main["core"]["user_results"]["result"], {"cursorType": "Bottom", "value": "cur"}]}})
    assert su["items"][0]["id"] == "alice" and su["items"][0]["metrics"]["followers"] == 100 and su["cursor"]

    u = xp.parse_get_user({"url": "https://x.com/gql", "body": {"user": main["core"]["user_results"]["result"]}})
    assert u["id"] == "alice" and u["metrics"]["posts"] == 55

    focal_url = "https://x.com/i/api/graphql/x/TweetDetail?variables=%7B%22focalTweetId%22%3A%2210001%22%7D"
    reply = _mk_tweet("10003", "carol", "nice!", legacy={"in_reply_to_status_id_str": "10001", "conversation_id_str": "10001"})
    post = xp.parse_get_post({"url": focal_url, "body": {"entries": [reply, main]}})
    assert post["id"] == "10001"

    comments = xp.parse_get_comments({"url": focal_url, "body": {"entries": [main, reply]}})
    assert [c["id"] for c in comments["items"]] == ["10003"] and comments["items"][0]["parent_id"] is None

    sub = _mk_tweet("10004", "dave", "sub reply", legacy={"in_reply_to_status_id_str": "10003", "conversation_id_str": "10001"})
    rep = xp.parse_get_replies({"url": "https://x.com/i/api/graphql/x/TweetDetail?variables=%7B%22focalTweetId%22%3A%2210003%22%7D", "body": {"entries": [reply, sub]}})
    assert rep["items"][0]["id"] == "10004" and rep["items"][0]["parent_id"] == "10003"

    tr = xp.parse_get_trending({"url": "https://x.com/gql", "body": {"trends": [{"itemType": "TimelineTrend", "name": "Python", "rank": 1, "trend_url": {"url": "twitter://search/?query=Python"}, "trend_metadata": {"meta_description": "12.3K posts", "domain_context": "Tech"}}]}})
    assert tr["kind"] == "topics" and tr["items"][0]["title"] == "Python" and tr["items"][0]["heat"] == 12300


def test_yt_contract_core_parsers():
    search_payload = {
        "ssr": True,
        "_tab": 1,
        "data": {
            "items": [
                {
                    "videoRenderer": {
                        "videoId": "vid1",
                        "title": {"simpleText": "Classic Video"},
                        "ownerText": {"runs": [{"text": "Chan1", "navigationEndpoint": {"browseEndpoint": {"browseId": "UC111", "canonicalBaseUrl": "/@chan1"}}}]},
                        "viewCountText": {"simpleText": "1,000 views"},
                        "publishedTimeText": {"simpleText": "2 days ago"},
                        "lengthText": {"simpleText": "3:45"},
                        "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/1.jpg", "width": 480}]},
                    }
                },
                {
                    "lockupViewModel": {
                        "contentId": "vid2",
                        "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                        "metadata": {"lockupMetadataViewModel": {"title": {"content": "Lockup Video"}, "metadata": {"contentMetadataViewModel": {"metadataRows": [{"metadataParts": [{"text": {"content": "Chan2"}}, {"text": {"content": "200 views"}}, {"text": {"content": "1 day ago"}}]}]}}}},
                        "contentImage": {"thumbnailViewModel": {"image": {"sources": [{"url": "https://i.ytimg.com/2.jpg", "width": 640}]}}},
                    }
                },
                {
                    "shortsLockupViewModel": {
                        "overlayMetadata": {"primaryText": {"content": "Short Clip"}, "secondaryText": {"content": "5K views"}},
                        "onTap": {"innertubeCommand": {"reelWatchEndpoint": {"videoId": "vid3"}}},
                        "thumbnail": {"sources": [{"url": "https://i.ytimg.com/3.jpg", "width": 320}]},
                    }
                },
                {"continuationCommand": {"token": "next_tok"}},
            ]
        },
    }
    sp = yp.parse_search_posts(search_payload)
    assert [v["id"] for v in sp["items"]] == ["vid1", "vid2", "vid3"] and sp["cursor"]

    su = yp.parse_search_users({
        "ssr": True,
        "_tab": 2,
        "data": {"items": [{"channelRenderer": {"channelId": "UC999", "title": {"simpleText": "MyChan"}, "subscribeButton": {}, "subscriberCountText": {"simpleText": "2.5K subscribers"}, "navigationEndpoint": {"browseEndpoint": {"browseId": "UC999", "canonicalBaseUrl": "/@mychan"}}, "thumbnail": {"thumbnails": [{"url": "//yt3/a.jpg", "width": 88}]}}}]},
    })
    assert su["items"][0]["id"] == "UC999" and su["items"][0]["avatar_url"].startswith("https://")

    post = yp.parse_get_post({
        "ssr": True,
        "player": {"videoDetails": {"videoId": "vid1", "title": "Watch", "shortDescription": "desc", "channelId": "UC111", "author": "Chan1", "lengthSeconds": "120", "viewCount": "5000"}, "microformat": {"playerMicroformatRenderer": {"publishDate": "2026-09-01"}}},
        "data": {"factoid": {"factoidRenderer": {"label": {"simpleText": "Likes"}, "value": {"simpleText": "321"}}}, "commentCount": {"simpleText": "45"}},
    })
    assert post["id"] == "vid1" and post["metrics"]["likes"] == 321 and post["metrics"]["comments"] == 45

    user = yp.parse_get_user({
        "ssr": True,
        "data": {"metadata": {"channelMetadataRenderer": {"externalId": "UC111", "title": "Chan1", "description": "about", "vanityChannelUrl": "https://www.youtube.com/@chan1"}}, "header": {"content": "1.2K subscribers 30 videos"}},
    })
    assert user["id"] == "UC111" and user["metrics"]["followers"] == 1200 and user["metrics"]["posts"] == 30

    comments_body = {
        "onResponseReceivedEndpoints": [
            {
                "reloadContinuationItemsCommand": {
                    "continuationItems": [
                        {
                            "commentThreadRenderer": {
                                "commentViewModel": {"commentId": "c1"},
                                "commentEntityPayload": {"properties": {"commentId": "c1", "targetId": "vid1", "content": {"content": "Great video"}, "publishedTime": "1 day ago"}, "author": {"displayName": "Viewer", "channelId": "UCv1"}, "toolbar": {"likeCountNotliked": "12", "replyCount": "3"}},
                                "replies": {"commentRepliesRenderer": {"contents": [{"continuationCommand": {"token": "rep_tok_1"}}]}},
                            }
                        },
                        {"continuationItemRenderer": {"continuationCommand": {"token": "page2_tok"}}},
                    ]
                }
            }
        ]
    }
    cm = yp.parse_get_comments({"url": "https://www.youtube.com/youtubei/v1/next", "_tab": 3, "body": comments_body})
    assert cm["items"][0]["raw"]["replies_token"] == "rep_tok_1" and cm["cursor"]

    rp = yp.parse_get_replies({"_tab": 3, "_comment_id": "c1", "body": comments_body})
    assert rp["items"] == []  # parent comment itself is filtered out

    tr = yp.parse_get_trending(search_payload)
    assert tr["kind"] == "posts" and len(tr["items"]) == 3
