"""Exercise digest pagination through the real 小红书 adapter with synthetic responses."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from sociallens.models.errors import ErrorCode, SocialLensError
from test_extension_link import _auth, _open


def _page(n, *, more=True):
    comment = {
        "note_id": "note",
        "id": f"c{n}",
        "content": f"comment {n}",
        "sub_comments": [{"id": f"r{n}", "content": f"reply {n}"}],
    }
    return {"_tab": 7, "data": {"comments": [comment], "has_more": more}}


def _digest(app, monkeypatch, responses, *, by_link=False, **params):
    sl = app.state.sl
    adapter = sl.registry.get("xiaohongshu")
    monkeypatch.setattr(adapter, "rate_limit", replace(adapter.rate_limit, interval_s=0))
    dispatch = AsyncMock(side_effect=responses)
    monkeypatch.setattr(sl.hub, "dispatch", dispatch)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        path = "/api/v1/xiaohongshu/posts/note/comments/digest"
        if by_link:
            path = "/api/v1/comments/digest"
            params["url"] = "https://www.xiaohongshu.com/explore/123456789012345678901234?xsec_token=demo"
        else:
            params["xsec_token"] = "demo"
        res = client.get(path, params={"include_post": False, "wait_s": 5, **params})
    assert res.status_code == 200, res.text
    assert dispatch.await_count == len(responses)
    assert sl.tasks.status()["xiaohongshu"]["page_loads_in_window"] == (2 if params.get("include_post") else 1)
    return res.json()["data"]


def test_note_navigation_parameters_stay_out_of_digest(app, monkeypatch):
    note_id = "123456789012345678901234"
    url = f"https://www.xiaohongshu.com/explore/{note_id}"
    short = "https://xhslink.com/a/example"
    expand = AsyncMock(return_value=f"{url}?xsec_token=demo_request&xsec_source=pc_search#demo_fragment")
    monkeypatch.setattr("sociallens.api.resolve.expand_short_link", expand)
    note = {"noteId": note_id, "title": "窗边", "xsecToken": "demo_detail"}
    sl = app.state.sl
    adapter = sl.registry.get("xiaohongshu")
    monkeypatch.setattr(adapter, "rate_limit", replace(adapter.rate_limit, interval_s=0))
    dispatch = AsyncMock(side_effect=[{"detail": {"note": note}}, _page(1, more=False)])
    monkeypatch.setattr(sl.hub, "dispatch", dispatch)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        res = client.get("/api/v1/comments/digest", params={"url": short + "?xsec_token=demo_short"})
    assert res.status_code == 200, res.text
    calls = [call.args[0] for call in dispatch.await_args_list]
    assert [c["action"] for c in calls] == ["get_post", "get_comments"]
    assert all("xsec_token=demo_request" in c["params"]["url"] for c in calls)
    digest = res.json()["data"]
    assert digest["post"]["url"] == url
    assert digest["resolved"] == {"platform": "xiaohongshu", "id": note_id, "url": url, "short_link": short}
    assert "demo_" not in res.text


@pytest.mark.parametrize("url", [
    "https://www.xiaohongshu.com/user/profile/123456789012345678901234",
    "https://xhslink.com/a/example",
])
def test_digest_bad_link_does_not_echo_parameters(client, monkeypatch, url):
    monkeypatch.setattr("sociallens.api.resolve.expand_short_link", AsyncMock(return_value=None))
    response = client.get("/api/v1/comments/digest", params={"url": url + "?xsec_token=demo_private"})
    assert response.status_code == 400
    assert "demo_private" not in response.text


@pytest.mark.parametrize("by_link", [True, False])
def test_preview_hides_only_display_names(app, monkeypatch, by_link):
    page = _page(1, more=False)
    page["data"]["comments"][0]["user_info"] = {"user_id": "u1", "nickname": "ExampleName"}
    d = _digest(app, monkeypatch, [page], by_link=by_link, hide_authors=True)
    assert "ExampleName" not in str(d)
    row = next(c for c in d["top_comments"] + d["others"] if c["text"] == "comment 1")
    assert row["author"] is None and row["author_ref"] == "A1"


@pytest.mark.parametrize(("more", "reason"), [(True, "max_pages"), (False, "no_more")])
def test_digest_twentieth_page(app, monkeypatch, more, reason):
    pages = [_page(i) for i in range(1, 20)] + [_page(20, more=more)]
    d = _digest(app, monkeypatch, pages)
    collect = d["collect"]
    assert collect["limit"] == 200 and collect["max_pages"] == 20
    assert collect["pages"] == 20 and collect["stopped_by"] == reason
    assert collect["pagination_exhausted"] is (not more)
    assert collect["complete"] is False and collect["count_comparison"] == "unknown"
    assert collect["error"] is None
    assert d["stats"]["fetched"] == 40


@pytest.mark.parametrize("total,comparison", [(381260, "below_reported"), (2, "matches_reported"), (1, "above_reported")])
def test_digest_checks_post_total_when_list_has_none(app, monkeypatch, total, comparison):
    note = {"noteId": "note", "interactInfo": {"commentCount": str(total)}}
    d = _digest(app, monkeypatch, [{"detail": {"note": note}}, _page(1, more=False)], include_post=True)
    assert d["stats"]["fetched"] == 2 and d["stats"]["reported_total"] == total
    assert d["collect"]["pagination_exhausted"] is True
    assert d["collect"]["count_comparison"] == comparison
    assert d["collect"]["complete"] is (total == 2)


@pytest.mark.parametrize("more", [True, False])
def test_digest_limit_counts_inline_replies(app, monkeypatch, more):
    d = _digest(app, monkeypatch, [_page(1), _page(2, more=more)], limit=3)
    collect = d["collect"]
    assert collect["pages"] == 2 and collect["stopped_by"] == "limit"
    assert collect["complete"] is False and collect["error"] is None
    assert d["stats"]["fetched"] == 3 and d["stats"]["replies"] == 1
    assert d["stats"]["top_level_with_text"] == 2


@pytest.mark.parametrize("code", [ErrorCode.CAPTCHA_REQUIRED, ErrorCode.RATE_LIMITED])
def test_digest_keeps_first_page_on_risk(app, monkeypatch, code):
    d = _digest(app, monkeypatch, [_page(1), SocialLensError(code)])
    collect = d["collect"]
    assert collect["status"] == "done" and collect["stopped_by"] == "error"
    assert collect["pages"] == 1 and collect["complete"] is False
    assert collect["error"]["code"] == code and d["stats"]["fetched"] == 2
    assert app.state.sl.tasks.status()["xiaohongshu"]["paused_for_s"] > 0


@pytest.mark.parametrize(
    "code", [ErrorCode.CAPTCHA_REQUIRED, ErrorCode.RATE_LIMITED, ErrorCode.NOT_LOGGED_IN, ErrorCode.TIMEOUT]
)
def test_detail_block_never_queues_comments(app, monkeypatch, code):
    sl = app.state.sl
    dispatch = AsyncMock(side_effect=SocialLensError(code))
    start = AsyncMock(side_effect=AssertionError("must not queue a second page"))
    monkeypatch.setattr(sl.hub, "dispatch", dispatch)
    monkeypatch.setattr(sl.collects, "start", start)
    with TestClient(app) as client, _open(client) as ws:
        _auth(ws, actions={"xiaohongshu": ["get_post", "get_comments"]})
        response = client.get(
            "/api/v1/xiaohongshu/posts/note/comments/digest", params={"xsec_token": "demo"}
        )
    assert response.status_code == SocialLensError(code).http_status
    assert response.json()["error"]["code"] == code
    assert dispatch.await_count == 1 and dispatch.await_args.args[0]["action"] == "get_post"
    start.assert_not_awaited()


def test_failed_xhs_response_does_not_look_like_end_of_list(app, monkeypatch):
    failed = {"success": False, "code": -1, "data": {}}
    d = _digest(app, monkeypatch, [_page(1), failed])
    assert d["collect"]["stopped_by"] == "error" and not d["collect"]["complete"]
    assert d["collect"]["error"]["code"] == "parse_error"
    assert d["stats"]["fetched"] == 2


@pytest.mark.parametrize("by_link", [False, True])
def test_explicit_page_budget_uses_same_tab_past_twenty(app, monkeypatch, by_link):
    d = _digest(app, monkeypatch, [_page(i) for i in range(21)], limit=500, max_pages=21, by_link=by_link)
    meta = d["collect"]
    assert meta["pages"] == meta["max_pages"] == 21 and meta["limit"] == 500
    assert meta["stopped_by"] == "max_pages" and not meta["complete"]
    assert d["stats"]["fetched"] == 42


@pytest.mark.parametrize(
    "path", ["/api/v1/comments/digest", "/api/v1/xiaohongshu/posts/note/comments/digest"]
)
@pytest.mark.parametrize("budget", [0, 101])
def test_invalid_page_budget_rejected_before_navigation(client, path, budget):
    response = client.get(path, params={"url": "BV1rpWjevEip", "max_pages": budget})
    assert response.status_code == 422


def test_expanded_budget_still_stops_on_rate_limit(app, monkeypatch):
    d = _digest(
        app, monkeypatch, [_page(1), SocialLensError(ErrorCode.RATE_LIMITED)], limit=1000, max_pages=100
    )
    assert d["collect"]["stopped_by"] == "error" and d["collect"]["error"]["code"] == "rate_limited"
    assert d["collect"]["pages"] == 1 and d["stats"]["fetched"] == 2
