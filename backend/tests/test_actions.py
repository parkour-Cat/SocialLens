"""POST /{platform}/actions/{action}: the one entry for platform-specific actions, so new kinds of
platforms add capabilities rather than routes and MCP tools."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sociallens.platforms.base import Capability
from sociallens.mcp.server import _compact_platform

from test_extension_link import _auth, _next_dispatch, _open


def _add_capability(app, platform: str, cap: Capability) -> None:
    adapter = app.state.sl.registry.get(platform)
    adapter.capabilities = {**adapter.capabilities, cap.action: cap}  # instance-level: other tests keep the class dict


def test_capabilities_flag_standard_and_internal(client):
    caps = {c["action"]: c for c in client.get("/api/v1/bilibili/capabilities").json()["data"]["capabilities"]}
    assert caps["search_posts"]["standard"] and not caps["search_posts"]["internal"]
    assert caps["echo"]["internal"] and caps["get_play_url"]["internal"]
    for pid in (p["id"] for p in client.get("/api/v1/platforms").json()["data"]):
        for c in client.get(f"/api/v1/{pid}/capabilities").json()["data"]["capabilities"]:
            # Today every non-plumbing action is a standard one; a new one must be deliberate.
            assert c["standard"] or c["internal"], f"{pid}.{c['action']} is neither standard nor internal"


def test_unknown_and_internal_actions_refused(client):
    r = client.post("/api/v1/bilibili/actions/nope", json={})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unsupported"
    assert "search_posts" in r.json()["error"]["details"]["actions"]
    assert "echo" not in r.json()["error"]["details"]["actions"]

    r = client.post("/api/v1/bilibili/actions/echo", json={})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unsupported"

    r = client.post("/api/v1/nope/actions/get_post", json={})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_platform"


def test_platform_specific_action_runs_and_caches(client, app):
    _add_capability(app, "reddit", Capability("get_wiki_pages", "call", "Wiki pages of a subreddit", 30000, params={"subreddit": "name without r/"}, kind="posts"))
    caps = {c["action"]: c for c in client.get("/api/v1/reddit/capabilities").json()["data"]["capabilities"]}
    assert caps["get_wiki_pages"]["params"] == {"subreddit": "name without r/"} and not caps["get_wiki_pages"]["standard"]

    with _open(client) as ws:
        _auth(ws, actions={"reddit": ["get_wiki_pages"]})  # the hub only routes actions a build advertises
        with ThreadPoolExecutor(1) as pool:
            body = {"params": {"subreddit": "python", "_instance": "evil", "allow_anonymous": True}}
            fut = pool.submit(client.post, "/api/v1/reddit/actions/get_wiki_pages", json=body)
            msg = _next_dispatch(ws)
            assert msg["action"] == "get_wiki_pages"
            assert msg["params"].get("subreddit") == "python"
            assert "_instance" not in msg["params"] and "allow_anonymous" not in msg["params"]
            ws.send_json({"type": "task.result", "id": msg["id"], "ok": True, "payload": {"items": [{"id": "w1", "title": "index"}], "cursor": "c2", "total": 1}})
            r = fut.result(timeout=10)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["data"]["items"][0]["id"] == "w1" and out["cursor"] == "c2" and out["query_id"]

    r = client.get("/api/v1/items/posts/reddit/w1/history")
    assert r.status_code == 200, r.text


def test_compact_platform_for_mcp(client):
    full = next(p for p in client.get("/api/v1/platforms").json()["data"] if p["id"] == "bilibili")
    c = _compact_platform(full, True)
    assert c["logged_in"] is True and c["login_url"]
    assert "search_posts" in c["actions"] and "echo" not in c["actions"] and "get_play_url" not in c["actions"]
    assert c["extra_actions"] == []
    assert "rate_limit" not in c and "capabilities" not in c
