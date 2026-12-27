"""Comment digest: the pure builder, and GET /{platform}/posts/{id}/comments/digest end to end
through the fake extension with the (scrubbed) bilibili fixtures."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from sociallens.digest import comment_digest
from sociallens.platforms.bilibili import parsers as bp
from sociallens.platforms.xiaohongshu import parsers as xhs
from sociallens.platforms.youtube import parsers as youtube
from test_extension_link import _auth, _next_dispatch, _open

FIX = Path(__file__).parent / "fixtures" / "bilibili"


def _fixture(name: str):
    path = FIX / f"{name}.json"
    if not path.exists():
        pytest.skip(f"fixture bilibili/{name} not recorded yet")
    return json.loads(path.read_text(encoding="utf-8"))


def _c(i, likes, text="hello", parent=None, day="2026-11-01", author="a", raw=None):
    return {"id": str(i), "platform": "x", "post_id": "p", "parent_id": parent, "author": {"id": f"account-{author}", "name": author}, "content": text, "likes": likes, "publish_time": f"{day}T10:00:00+00:00", "raw": raw or {}}


def test_builder_ranks_counts_and_compacts():
    comments = [
        _c(1, 5, "first\nline   two"),
        _c(2, 100, "top", author="b", raw={"rcount": 7}),
        _c(3, 0, "", author="b"),  # sticker only: counted, not listed
        _c(4, 3, "x" * 500, parent="2", day="2026-11-02"),
        _c(2, 100, "top", author="b"),  # duplicate id across pages
    ]
    post = {"id": "p", "title": "T", "author": {"name": "up"}, "url": "u", "metrics": {"comments": 40, "likes": None, "views": 9}}
    d = comment_digest(comments, post, top_n=2)
    s = d["stats"]
    assert s["fetched"] == 4 and s["top_level"] == 3 and s["replies"] == 1 and s["without_text"] == 1
    assert s["reported_total"] == 40 and d["post"]["metrics"] == {"comments": 40, "views": 9}
    assert s["first"].startswith("2026-11-01") and s["last"].startswith("2026-11-02")
    assert s["without_likes"] == 0
    assert s["likes"] == {"sum": 108, "max": 100, "median": 4.0, "top2_share": round(105 / 108, 3)}
    assert s["repeat_authors"] == [
        {"author": "a", "author_ref": "A1", "comments": 2},
        {"author": "b", "author_ref": "A2", "comments": 2},
    ]
    assert s["top_level_accounts"] == 2 and s["top_level_without_author_ref"] == 0
    assert [c["likes"] for c in d["top_comments"]] == [100, 5] and [c["likes"] for c in d["others"]] == [3]
    assert d["top_comments"][0]["replies"] == 7 and d["top_comments"][0]["time"] == "2026-11-01 10:00"
    assert s["comment_time_offset"] == "+00:00"
    assert d["top_comments"][1]["text"] == "first line two"
    assert len(d["others"][0]["text"]) == 300 and d["others"][0]["text"].endswith("…") and d["others"][0]["reply_to"] == "2"
    assert "raw" not in json.dumps(d)


def test_xhs_missing_likes_do_not_become_zero_or_fill_the_leaderboard():
    rows = xhs.parse_get_comments({"data": {"comments": [
        {"id": "a", "content": "unknown", "sub_comments": [{"id": "b", "content": "reply", "like_count": "20"}]},
        {"id": "c", "content": "zero", "like_count": "0"},
        {"id": "d", "content": "ten", "like_count": "10"},
    ]}})["items"]
    d = comment_digest(rows)
    assert d["stats"]["without_likes"] == 1
    assert d["stats"]["likes"] == {"sum": 30, "max": 20, "median": 10, "top20_share": None}
    assert [c["likes"] for c in d["top_comments"]] == [20, 10, 0]
    assert d["top_comments"][0]["parent_ref"] == "O1"
    assert [(c["ref"], c["text"], c["likes"]) for c in d["others"]] == [("O1", "unknown", None)]


def test_like_coverage_counts_unique_replies_and_non_text_records():
    missing = _c(2, None, "", parent="1")
    d = comment_digest([_c(1, 10), missing, missing, _c(3, 50, ""), _c(4, 5), _c(5, None)], top_n=1)
    assert d["stats"]["fetched"] == 5 and d["stats"]["without_likes"] == 2
    assert d["stats"]["likes"] == {"sum": 65, "max": 50, "median": 10, "top1_share": None}
    assert [c["likes"] for c in d["top_comments"]] == [10]
    assert [(c["ref"], c["likes"]) for c in d["others"]] == [("O1", 5), ("O2", None)]


def test_unknown_likes_keep_readable_text_and_thread_links():
    d = comment_digest([{"id": "1", "content": "question"}, _c(2, None, "reply", parent="1")])
    assert d["stats"]["without_likes"] == 2 and d["stats"]["top_level_with_text"] == 1
    assert d["stats"]["likes"] == {"sum": None, "max": None, "median": None, "top20_share": None}
    assert d["top_comments"] == []
    assert [(c["ref"], c["likes"]) for c in d["others"]] == [("O1", None), ("O2", None)]
    assert d["others"][1]["parent_ref"] == "O1"


@pytest.mark.parametrize(("values", "total", "median"), [([0, 0], 0, 0), ([5, -3, 0], 2, 0)])
def test_zero_or_signed_scores_cannot_measure_concentration(values, total, median):
    d = comment_digest([_c(i, v) for i, v in enumerate(values)], top_n=1)
    assert d["stats"]["without_likes"] == 0
    assert d["stats"]["likes"] == {"sum": total, "max": max(values), "median": median, "top1_share": None}


def test_youtube_vote_count_preserves_real_zero_before_fallback():
    rows = youtube.parse_get_comments({"comments": [
        {"commentId": "a", "contentText": "zero", "voteCount": {"simpleText": "0"}},
        {"commentId": "b", "contentText": "zero", "voteCount": 0, "toolbar": {"likeCountNotliked": "3"}},
        {"commentId": "c", "contentText": "fallback", "toolbar": {"likeCountNotliked": "4"}},
        {"commentId": "d", "contentText": "unknown"},
    ]})["items"]
    assert [c["likes"] for c in rows] == [0, 0, 4, None]


def test_account_refs_separate_namesakes_and_follow_renames_across_groups():
    first = _c(1, 3, author="same")
    second = _c(2, 9, author="different")
    second["author"]["name"] = "same"
    renamed = _c(3, 1, parent="1", author="different")
    renamed["author"]["name"] = "new"
    d = comment_digest([first, second, renamed, first, _c(4, 0, "", author="other")], top_n=1)
    rows = d["top_comments"] + d["others"]
    assert [row["author_ref"] for row in rows] == ["A2", "A1", "A2"]
    assert d["stats"]["top_level_accounts"] == 2
    assert d["stats"]["repeat_authors"] == [{"author": "same", "author_ref": "A2", "comments": 2}]
    assert "account-" not in json.dumps(d)
    assert comment_digest([second])["top_comments"][0]["author_ref"] == "A1"


def test_unknown_authors_neither_merge_nor_count_as_distinct_accounts():
    authors = [None, {"name": "same"}] + [
        {"name": "same", "id": value} for value in (None, " ", "None", "null", 0, "000000", "[deleted]")
    ]
    rows = [dict(_c(i, 1), author=a) for i, a in enumerate(authors)]
    d = comment_digest([*rows, dict(_c(50, 1, parent="1"), author=None), _c(51, 0, "")])
    assert all("author_ref" not in row for row in d["top_comments"])
    assert d["stats"]["repeat_authors"] == []
    assert d["stats"]["top_level_accounts"] == 0
    assert d["stats"]["top_level_without_author_ref"] == len(authors)


def test_youtube_name_fallback_is_unknown_even_when_mixed_with_identified_channels():
    comments = [
        {"commentId": str(i), "contentText": {"simpleText": "question"},
         "author": {"displayName": "same", "channelId": channel}}
        for i, channel in enumerate([None, None, "channel-a", "channel-b"])
    ]
    rows = youtube.parse_get_comments({"comments": comments})["items"]
    d = comment_digest(rows)
    assert [r.get("author_ref") for r in d["top_comments"] + d["others"]] == [None, None, "A1", "A2"]
    assert d["stats"]["top_level_without_author_ref"] == 2
    assert d["stats"]["top_level_accounts"] == 2 and not d["stats"]["repeat_authors"]


def test_reddit_handle_is_an_account_even_when_it_matches_the_display_name():
    rows = [dict(_c(i, 1), platform="reddit", author={"name": "name", "id": "name"}) for i in (1, 2)]
    assert comment_digest(rows)["stats"]["top_level_accounts"] == 1


@pytest.mark.parametrize("n", [19, 20, 25])
def test_five_requests_can_come_from_one_or_five_accounts_with_the_same_name(n):
    rows = [_c(i, 0, "request" if i < 5 else "other", author=str(i)) for i in range(n)]
    for row in rows[:5]:
        row["author"]["name"] = "same"
    separate = comment_digest(rows)
    assert separate["stats"]["top_level_accounts"] == n and not separate["stats"]["repeat_authors"]
    for row in rows[:5]:
        row["author"]["id"] = "one"
    repeated = comment_digest(rows)
    assert repeated["stats"]["top_level_accounts"] == n - 4
    assert repeated["stats"]["repeat_authors"] == [{"author": "same", "author_ref": "A1", "comments": 5}]


def test_relative_times_are_shown_as_given_and_not_binned():
    comments = [_c(i, i, raw={"published_text": "1 year ago"}) for i in range(5)]
    d = comment_digest(comments)
    assert d["stats"]["busiest_days"] is None and "relative" in d["stats"]["time_note"]
    assert {c["time"] for c in d["top_comments"]} == {"1 year ago"}
    assert "comment_time_offset" not in d["stats"]
    assert "time_note" not in comment_digest([_c(1, 1)])["stats"]


@pytest.mark.parametrize(("timestamps", "offset"), [
    (["2026-12-03T22:30:00Z", "2026-12-04T07:15:00+00:00"], "+00:00"),
    (["2026-12-03T08:00:02+08:00", None], "+08:00"),
    (["2026-12-03T08:00:02-03:30"], "-03:30"),
    (["2026-12-03T08:00:00+08:00", "2026-12-03T04:00:00Z"], None),
    (["2026-12-03T08:00:00", "2026-12-03T08:00:00Z"], None),
    (["2026-12-03"], None),
    (["invalid"], None),
    ([None], None),
])
def test_shared_offset_refers_only_to_visible_dated_comments(timestamps, offset):
    rows = [dict(_c(i, 10 - i), publish_time=t) for i, t in enumerate(timestamps)]
    d = comment_digest([*rows, _c(99, 0, "")], {"publish_time": "2026-01-01T08:00:00+05:00"}, top_n=1)
    if offset is None:
        assert "comment_time_offset" not in d["stats"]
    else:
        assert d["stats"]["comment_time_offset"] == offset
    assert [r["time"] for r in d["top_comments"] + d["others"]] == [
        t[:16].replace("T", " ") if t else None for t in timestamps
    ]


def test_builder_handles_nothing():
    d = comment_digest([], None)
    assert d["post"] is None and d["stats"]["fetched"] == 0 and d["stats"]["without_likes"] == 0
    assert d["stats"]["likes"] == {"sum": None, "max": None, "median": None, "top20_share": None}
    assert d["stats"]["top_level_with_text"] == 0
    assert d["stats"]["reported_total_source"] is None
    assert d["top_comments"] == [] and d["others"] == []


@pytest.mark.parametrize("n", [1, 19, 20])
def test_text_roots_exclude_empty_rows_duplicate_ids_and_replies(n):
    roots = [_c(i, 0, f"question {i}") for i in range(1, n + 1)]
    thread = [_c(i, 1, "reply", parent="1") for i in range(100, 125)]
    d = comment_digest([*roots, roots[0], *thread, _c(200, 2, "  "), _c(201, 3, "", parent="1")])
    stats = d["stats"]
    assert stats["top_level"] == n + 1 and stats["replies"] == 26
    assert stats["without_text"] == 2 and stats["top_level_with_text"] == n
    assert len(d["top_comments"] + d["others"]) == n + 25


def test_reply_refs_follow_digest_order_and_only_link_visible_targets():
    comments = [
        _c(1, 5), _c(2, 8, parent="1"), _c(3, 2, parent="2"),
        _c(4, 1, parent="999"), _c(5, 20, ""), _c(6, 0, parent="5"),
    ]
    d = comment_digest(comments, top_n=1)
    rows = d["top_comments"] + d["others"]
    assert [c["ref"] for c in rows] == ["T1", "O1", "O2", "O3", "O4"]
    assert rows[0]["parent_ref"] == "O1" and rows[0]["reply_to"] == "1"
    assert rows[2]["parent_ref"] == "T1"
    assert all("parent_ref" not in rows[i] for i in (1, 3, 4))


@pytest.mark.parametrize(("post_total", "list_total", "expected", "source"), [
    (None, None, None, None), (None, 0, 0, "comment_list"), (None, 46064, 46064, "comment_list"),
    (0, 15, 0, "post"), (63, 12, 63, "post"),
])
def test_reported_total_prefers_post_including_zero(post_total, list_total, expected, source):
    post = {"metrics": {"comments": post_total}}
    d = comment_digest([], post, list_total=list_total)
    assert d["stats"]["reported_total"] == expected
    assert d["stats"]["reported_total_source"] == source
    assert d["post"]["metrics"].get("comments") == post_total


def test_youtube_first_page_total_survives_followup_without_header(client):
    first = {
        "_tab": 7,
        "commentsHeaderRenderer": {"countText": {"simpleText": "46,064 Comments"}},
        "commentRenderer": {"commentId": "a", "contentText": {"simpleText": "First"}},
        "onResponseReceivedEndpoints": [{"appendContinuationItemsAction": {"continuationItems": [
            {"continuationItemRenderer": {"continuationCommand": {"token": "page-2"}}}
        ]}}],
    }
    last = {"commentRenderer": {"commentId": "b", "contentText": {"simpleText": "Second"}}}
    with _open(client) as ws, ThreadPoolExecutor(1) as pool:
        _auth(ws, actions={"youtube": ["get_comments"]})
        fut = pool.submit(client.get, "/api/v1/youtube/posts/test/comments/digest", params={"include_post": False})
        for page in (first, last):
            m = _next_dispatch(ws)
            ws.send_json({"type": "task.result", "id": m["id"], "ok": True, "payload": page})
        res = fut.result(timeout=20)
    assert res.status_code == 200, res.text
    d = res.json()["data"]
    assert d["resolved"] == {"platform": "youtube", "id": "test"}
    assert d["collect"]["pages"] == 2 and d["collect"]["total"] == 46064
    assert d["collect"]["pagination_exhausted"] is True
    assert d["collect"]["complete"] is False
    assert d["collect"]["count_comparison"] == "below_reported"
    assert d["stats"]["reported_total"] == 46064 and d["stats"]["reported_total_source"] == "comment_list"
    assert d["stats"]["top_level_with_text"] == 2 and d["post"] is None


@pytest.mark.parametrize(("by_link", "detail_error"), [(False, False), (True, False), (False, True)])
def test_digest_without_post_preserves_the_source(client, by_link, detail_error):
    url = "https://www.youtube.com/watch?v=demoVideo01"
    path = "/api/v1/comments/digest" if by_link else "/api/v1/youtube/posts/demoVideo01/comments/digest"
    params = {} if detail_error else {"include_post": False}
    if by_link:
        params["url"] = url
    with _open(client) as ws, ThreadPoolExecutor(1) as pool:
        _auth(ws, actions={"youtube": ["get_post", "get_comments"]})
        fut = pool.submit(client.get, path, params=params)
        if detail_error:
            detail = _next_dispatch(ws)
            ws.send_json({"type": "task.result", "id": detail["id"], "ok": False,
                          "error": {"code": "not_found", "message": "missing detail"}})
        m = _next_dispatch(ws)
        payload = {"commentRenderer": {"commentId": "c", "contentText": {"simpleText": "question"}}}
        ws.send_json({"type": "task.result", "id": m["id"], "ok": True, "payload": payload})
        res = fut.result(timeout=20)
    assert m["action"] == "get_comments" and m["params"]["page_params"]["id"] == "demoVideo01"
    assert res.status_code == 200, res.text
    d = res.json()["data"]
    assert d["post"] is None
    if detail_error:
        assert detail["action"] == "get_post" and d["post_error"]["code"] == "not_found"
    else:
        assert "post_error" not in d
    expected = {"platform": "youtube", "id": "demoVideo01"}
    if by_link:
        expected["url"] = url
    assert d["resolved"] == expected
    assert d["stats"]["without_likes"] == 1 and d["top_comments"] == []
    assert d["others"][0]["text"] == "question" and d["others"][0]["likes"] is None


def test_builder_on_real_bilibili_comments():
    items = bp.parse_get_comments(_fixture("get_comments"))["items"]
    d = comment_digest(items, bp.parse_get_post(_fixture("get_post")))
    assert d["stats"]["fetched"] == len({c["id"] for c in items})
    assert d["top_comments"] and all(c["text"] for c in d["top_comments"])
    likes = [c["likes"] for c in d["top_comments"] + d["others"]]
    assert likes == sorted(likes, reverse=True)
    assert d["post"]["title"] and d["post"]["metrics"]["comments"] is not None


def test_endpoint_collects_and_digests(client):
    post_raw, comments_raw = _fixture("get_post"), _fixture("get_comments")
    with _open(client) as ws:
        _auth(ws, actions={"bilibili": ["get_post", "get_comments"]})
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(client.get, "/api/v1/bilibili/posts/BV1xx/comments/digest", params={"limit": 5})
            m = _next_dispatch(ws)
            assert m["action"] == "get_post" and m["params"]["id"] == "BV1xx"
            ws.send_json({"type": "task.result", "id": m["id"], "ok": True, "payload": post_raw})
            m = _next_dispatch(ws)
            assert m["action"] == "get_comments" and m["params"]["post_id"] == "BV1xx"
            ws.send_json({"type": "task.result", "id": m["id"], "ok": True, "payload": comments_raw})
            r = fut.result(timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["post"]["title"] and d["stats"]["fetched"] >= 5
    assert d["collect"]["stopped_by"] == "limit" and d["collect"]["status"] == "done"
    assert d["top_comments"] and "raw" not in json.dumps(d)


def test_endpoint_without_extension_reports_the_error(client):
    r = client.get("/api/v1/bilibili/posts/BV1xx/comments/digest")
    assert r.status_code == 503 and r.json()["error"]["code"] == "extension_offline"
