"""Queue resilience tests: fail-fast pauses, queued-task abortion, instant resume, and cancel during throttle."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from sociallens.platforms.base import RateLimit
from test_extension_link import _auth, _next_dispatch, _open


def test_pause_fail_fast_for_captcha_and_rate_limit(client):
    with _open(client) as ws:
        _auth(ws)
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
            msg = _next_dispatch(ws)
            ws.send_json({"type": "task.result", "id": msg["id"], "ok": False, "error": {"code": "captcha_required", "message": "slider"}})
            r1 = fut.result(timeout=5)
        assert r1.status_code == 423 and r1.json()["error"]["code"] == "captcha_required"

        t0 = time.monotonic()
        r2 = client.post("/api/v1/bilibili/echo", json={})
        assert time.monotonic() - t0 < 1.0
        assert r2.status_code == 423
        err2 = r2.json()["error"]
        assert err2["code"] == "captcha_required"
        assert err2["hint"] and "/api/v1/bilibili/resume" in err2["hint"]
        assert err2["details"]["retry_after_s"] >= 1
        assert "hint" in err2["details"] and "/api/v1/bilibili/resume" in err2["details"]["hint"]

        q_status = client.get("/api/v1/status").json()["data"]["queues"]["bilibili"]
        assert q_status["paused_for_s"] > 0 and q_status["pause_reason"] == "captcha_required"

        # Resume clears pause and reason immediately
        r_res = client.post("/api/v1/bilibili/resume")
        assert r_res.status_code == 200
        assert r_res.json()["data"]["paused_for_s"] == 0 and r_res.json()["data"]["pause_reason"] is None

        # rate_limited maps to 429 and pauses with pause_reason="rate_limited"
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
            msg = _next_dispatch(ws)
            ws.send_json({"type": "task.result", "id": msg["id"], "ok": False, "error": {"code": "rate_limited", "message": "412"}})
            r3 = fut.result(timeout=5)
        assert r3.status_code == 429 and r3.json()["error"]["code"] == "rate_limited"

        t0 = time.monotonic()
        r4 = client.post("/api/v1/bilibili/echo", json={})
        assert time.monotonic() - t0 < 1.0
        assert r4.status_code == 429
        assert r4.json()["error"]["code"] == "rate_limited"
        assert r4.json()["error"]["details"]["retry_after_s"] >= 1


def test_queued_task_fails_fast_when_prior_task_triggers_pause(client, app):
    adapter = app.state.sl.registry.get("bilibili")
    original = adapter.rate_limit
    adapter.rate_limit = RateLimit(interval_s=0.0, jitter_s=0.0, page_loads=0)
    try:
        with _open(client) as ws:
            _auth(ws)
            with ThreadPoolExecutor(2) as pool:
                f1 = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
                m1 = _next_dispatch(ws)
                # Submit task 2 while task 1 is in flight so it sits in the queue.
                f2 = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if client.get("/api/v1/status").json()["data"]["queues"]["bilibili"]["pending"] >= 1:
                        break
                    time.sleep(0.02)

                t0 = time.monotonic()
                ws.send_json({"type": "task.result", "id": m1["id"], "ok": False, "error": {"code": "captcha_required", "message": "verify"}})
                r1 = f1.result(timeout=5)
                r2 = f2.result(timeout=5)
                assert time.monotonic() - t0 < 2.0
            assert r1.status_code == 423
            assert r2.status_code == 423 and r2.json()["error"]["code"] == "captcha_required"
            assert r2.json()["error"]["details"]["retry_after_s"] >= 1
    finally:
        adapter.rate_limit = original


def test_resume_allows_immediate_dispatch(client, app):
    adapter = app.state.sl.registry.get("bilibili")
    original = adapter.rate_limit
    adapter.rate_limit = RateLimit(interval_s=0.0, jitter_s=0.0, page_loads=0)
    try:
        with _open(client) as ws:
            _auth(ws)
            with ThreadPoolExecutor(1) as pool:
                f1 = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
                m1 = _next_dispatch(ws)
                ws.send_json({"type": "task.result", "id": m1["id"], "ok": False, "error": {"code": "captcha_required", "message": "slider"}})
                assert f1.result(timeout=5).status_code == 423

            assert client.post("/api/v1/bilibili/resume").status_code == 200
            t0 = time.monotonic()
            with ThreadPoolExecutor(1) as pool:
                f2 = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
                m2 = _next_dispatch(ws)
                ws.send_json({"type": "task.result", "id": m2["id"], "ok": True, "payload": {"ok": True}})
                r2 = f2.result(timeout=5)
            assert time.monotonic() - t0 < 2.0 and r2.status_code == 200
    finally:
        adapter.rate_limit = original


def test_cancel_during_budget_wait_skips_execution_and_budget(client, app):
    adapter = app.state.sl.registry.get("bilibili")
    original = adapter.rate_limit
    adapter.rate_limit = RateLimit(interval_s=0.0, jitter_s=0.0, page_loads=1, window_s=5.0)
    try:
        with _open(client) as ws:
            _auth(ws)
            nav = {"action": "navigate", "params": {"url": "https://www.bilibili.com/", "page_action": "echo"}}
            with ThreadPoolExecutor(1) as pool:
                f1 = pool.submit(client.post, "/api/v1/bilibili/run", json=nav)
                m1 = _next_dispatch(ws)
                ws.send_json({"type": "task.result", "id": m1["id"], "ok": True, "payload": {"n": 1}})
                assert f1.result(timeout=5).status_code == 200

            # Start a 2nd navigate task directly via TaskManager so we can cancel it mid-budget-wait.
            with ThreadPoolExecutor(1) as pool:
                f2 = pool.submit(client.post, "/api/v1/bilibili/run", json={**nav, "timeout_s": 0.4})
                saw_budget_wait = False
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    q_st = client.get("/api/v1/status").json()["data"]["queues"]["bilibili"]
                    if q_st["budget_wait_s"] > 0:
                        saw_budget_wait = True
                        break
                    time.sleep(0.02)
                assert saw_budget_wait, "expected task to enter page-load budget wait"
                # Find the queued task and cancel it explicitly.
                tasks = client.get("/api/v1/tasks?platform=bilibili&status=queued").json()["data"]
                assert tasks, "expected queued task waiting on page-load budget"
                t2_id = tasks[0]["id"]
                t0 = time.monotonic()
                rc = client.post(f"/api/v1/tasks/{t2_id}/cancel")
                assert rc.status_code == 200 and rc.json()["data"]["status"] == "cancelled"
                assert time.monotonic() - t0 < 1.0
                f2.result(timeout=5)

            # Budget wait cleared and only the first page load was recorded.
            q_obj = app.state.sl.tasks._queues["bilibili"]
            deadline = time.monotonic() + 1.0
            while q_obj.budget_wait_until > 0 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert q_obj.budget_wait_until == 0.0
            assert len(q_obj.page_loads) == 1

            # Verify no phantom dispatch arrives for the cancelled task.
            with ThreadPoolExecutor(1) as pool:
                f3 = pool.submit(client.post, "/api/v1/bilibili/echo", json={})
                m3 = _next_dispatch(ws)
                assert m3["action"] == "echo"
                ws.send_json({"type": "task.result", "id": m3["id"], "ok": True, "payload": {"n": 3}})
                assert f3.result(timeout=5).status_code == 200
    finally:
        adapter.rate_limit = original


def test_default_error_hints(client):
    r_off = client.get("/api/v1/bilibili/search?keyword=x")
    assert r_off.status_code == 503
    err = r_off.json()["error"]
    assert err["code"] == "extension_offline"
    assert "doctor" in err["hint"] or "Chrome" in err["hint"]

    from sociallens.models.errors import ErrorCode, SocialLensError

    e = SocialLensError(ErrorCode.NOT_LOGGED_IN, "not logged in")
    d = e.to_dict()
    assert d["code"] == "not_logged_in" and "Sign in" in d["hint"]


def test_action_rate_limit_and_parse_error_trace(client, app):
    adapter = app.state.sl.registry.get("bilibili")
    orig_rl = adapter.rate_limit
    orig_arl = adapter.action_rate_limits
    adapter.rate_limit = RateLimit(interval_s=0.0, jitter_s=0.0, page_loads=0)
    adapter.action_rate_limits = {"search_posts": RateLimit(interval_s=0.0, jitter_s=0.0, page_loads=1, window_s=5.0)}
    try:
        with _open(client) as ws:
            _auth(ws, actions={"bilibili": ["search_posts", "get_post"]})
            nav = {"action": "navigate", "params": {"url": "https://www.bilibili.com/", "page_action": "echo"}}
            # Send a payload that breaks bilibili parse_search_posts to verify redacted trace creation.
            with ThreadPoolExecutor(1) as pool:
                f = pool.submit(client.get, "/api/v1/bilibili/search?keyword=test")
                m = _next_dispatch(ws)
                ws.send_json({"type": "task.result", "id": m["id"], "ok": True, "payload": {"bad": "SENSITIVE_BODY", "cookie": "SESSDATA=abc"}})
                r = f.result(timeout=5)
            assert r.status_code == 502 and r.json()["error"]["code"] == "parse_error"
            traces = app.state.sl.traces.list_recent("bilibili")
            assert traces and traces[0]["source"] == "parse_error"
            blob = str(traces[0])
            assert "SENSITIVE_BODY" not in blob and "SESSDATA=abc" not in blob
            assert traces[0]["shape"]["cookie"] == "<redacted>"

            # Non-search action is unaffected by search_posts action_rate_limits.
            with ThreadPoolExecutor(1) as pool:
                f2 = pool.submit(client.post, "/api/v1/bilibili/run", json=nav)
                m2 = _next_dispatch(ws)
                ws.send_json({"type": "task.result", "id": m2["id"], "ok": True, "payload": {"ok": 1}})
                assert f2.result(timeout=5).status_code == 200
            q_obj = app.state.sl.tasks._queues["bilibili"]
            assert len(q_obj.action_page_loads.get("search_posts", ())) == 0
    finally:
        adapter.rate_limit = orig_rl
        adapter.action_rate_limits = orig_arl
