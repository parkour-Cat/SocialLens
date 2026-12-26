"""Exercise account-specific writing samples independently from the performance baseline."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/platform-drafts/scripts/compare_posts.py"
SAMPLES = ROOT / "docs/skills/examples/account-voice"


def _post(key, **changes):
    return {
        "platform": "bilibili",
        "id": str(key),
        "author": {"id": "PRIVATE", "name": "shared"},
        "type": "video",
        "publish_time": "2026-12-11T00:00:00+00:00",
        "title": f"PRIVATE title {key}",
        "content": "PRIVATE description",
        "metrics": {"views": key},
        **changes,
    }


def _run(payload, *args, platform="bilibili", account=1, metric="views", as_of="2026-12-13"):
    return subprocess.run(
        [
            sys.executable,
            SCRIPT,
            "--account-row",
            str(account),
            "--platform",
            platform,
            "--source",
            "creator",
            "--metric",
            metric,
            *(["--as-of", as_of] if as_of else []),
            *args,
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
    )


def _report(*args, **kwargs):
    result = _run(*args, **kwargs)
    result.check_returncode()
    assert "PRIVATE" not in result.stdout + result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("account", [0, 2, 3, 4, 5, 6, 7, 9])
def test_requires_a_known_reference_in_selection(account):
    payload = {
        "items": [
            _post(1),
            _post(2, author=None),
            _post(3, author={"id": "shared", "name": "shared"}),
            _post(4, type=None),
            _post(5, author={"id": "0"}),
            _post(6, id=None),
            _post(7),
            _post(8),
        ]
    }
    result = _run(payload, "--rows", "1", "2", "3", "4", "5", "6", account=account)
    assert result.returncode == 2 and "PRIVATE" not in result.stderr + result.stdout


def test_account_and_format_precede_performance_selection():
    rows = [
        _post(1, author={"id": "other", "name": "shared"}),
        _post(2),
        _post(3, author={"id": "PRIVATE", "platform": "x"}),
        _post(4, author=None),
        _post(5, type="article"),
        _post(6, raw={"shorts": True}),
        _post(7, metrics={}),
        _post(8, publish_time=None),
        _post(9, publish_time="2026-10-02T08:00:00+08:00"),
        _post(10, author={"id": "PRIVATE", "name": "changed"}),
    ]
    d = _report({"items": rows}, account=2)
    assert d["writing"] == {"title": ["P2", "P7", "P10"], "content": ["P2"]}
    assert [r["ref"] for r in d["sample"]] == ["P2", "P10"]
    assert d["reason"] == "small_sample"


def test_alias_and_text_dedup_are_independent_of_metrics():
    rows = [
        _post(1, id="BVsample", content=None),
        _post(1, id="av200", title="different title"),
        _post(1, id="BVsample", raw={"aid": 200}),
        _post(2, title=" ＰＲＩＶＡＴＥ  title 1 ", content="  "),
        _post(3, title=None, content="other"),
        _post(4, title="other", content=None, metrics=None),
    ]
    d = _report({"data": {"items": rows}})
    assert d["writing"] == {"title": ["P1", "P6"], "content": ["P2", "P5"]}
    assert [r["ref"] for r in d["sample"]] == ["P1", "P4", "P5"]


def test_cached_creator_query_uses_only_historical_metrics():
    rows = [_post(i, metrics_then={"views": 100 - i}) for i in range(1, 6)]
    rows += [_post(6, metrics_then=None), _post(7)]
    d = _report({"data": {"action": "get_user_posts", "at": "2026-12-13T00:00:00Z", "items": rows}})
    assert d["metric_field"] == "metrics_then"
    assert d["high"] == "P1" and d["median"] == 97
    assert d["excluded"] == {"P6": "unknown_metric", "P7": "unknown_metric"}
    assert len(d["writing"]["title"]) == 7


def test_history_cannot_promote_search_or_replace_capture_date():
    q = {
        "items": [_post(i, metrics_then={"views": i}) for i in range(1, 6)],
        "action": "search",
        "at": "2026-12-13T08:00:00+08:00",
    }
    assert _report(q)["reason"] == "selected_feed"
    q["at"] = "2026-12-11T08:00:00+08:00"
    assert _run(q).returncode == 2


@pytest.mark.parametrize("platform", ["zhihu", "linkedin"])
def test_quoted_titles_are_not_writer_samples(platform):
    row = _post(
        1,
        platform=platform,
        id="answer:1" if platform == "zhihu" else "1",
        type="text",
        raw={"kind": "answer", "article_url": "PRIVATE"},
    )
    d = _report({"items": [row]}, platform=platform)
    assert d["writing"] == {"title": [], "content": ["P1"]}


def test_documented_voice_example():
    payload = json.loads((SAMPLES / "history.json").read_text())
    d = _report(payload, "--rows", "1", "2", "3", "4", "5", "6", "7", "8")
    assert d["writing"] == {"title": ["P1", "P2", "P3", "P4", "P5", "P6"], "content": ["P1"]}
    assert d["high"] == "P4" and d["typical"] == "P2" and d["median"] == 810
    assert d["metric_conflicts"] == {"P7": "P4"}
    assert len(d["sample"]) == 5


def test_report_conflicting_aliases_only_when_two_measurements_disagree():
    rows = [_post(1), _post(1, metrics={}), _post(1), _post(1, metrics={"views": 0})]
    result = _report({"items": rows})
    assert result["metric_conflicts"] == {"P4": "P1"}
    assert len(result["sample"]) == 1 and result["sample"][0]["value"] == 1


@pytest.mark.parametrize(("platform", "key"), [("x", "rest_id"), ("tiktok", "user_id")])
def test_handle_reuse_and_rename(platform, key):
    rows = [
        _post(i, platform=platform, author={"id": handle, "raw": {key: stable}})
        for i, (handle, stable) in enumerate(
            [("first", "123"), ("first", "456"), ("changed", 123), ("first", None)], 1
        )
    ]
    result = _report({"items": rows}, platform=platform)
    assert result["writing"]["title"] == ["P1", "P3"]
    assert [r["ref"] for r in result["sample"]] == ["P1", "P3"]


def test_real_history_response_keeps_snapshot_separate_from_updated_cache(app, client):
    db = app.state.sl.db
    rows = [_post(i, publish_time=datetime.now(timezone.utc).isoformat()) for i in range(1, 6)]
    db.upsert_items("posts", "bilibili", rows)
    query_id = db.save_query("bilibili", "get_user_posts", {"id": "PRIVATE"}, "posts", rows)
    db.upsert_items("posts", "bilibili", [dict(rows[0], metrics={"views": 9999})])
    payload = client.get(f"/api/v1/queries/{query_id}").json()
    assert payload["data"]["items"][0]["metrics"]["views"] == 9999
    result = _report(payload, as_of=None)
    assert result["high"] == "P5" and result["sample"][0]["value"] == 1


def test_history_uses_query_utc_day_by_default():
    query = {
        "action": "get_user_posts",
        "at": "2026-12-14T00:10:00+08:00",
        "items": [_post(1, metrics_then={"views": 75})],
    }
    result = subprocess.run(
        [sys.executable, SCRIPT, "--source", "creator", "--platform", "bilibili", "--metric", "views"],
        input=json.dumps(query),
        text=True,
        capture_output=True,
        check=True,
    )
    assert json.loads(result.stdout)["as_of_utc"] == "2026-12-13"


@pytest.mark.parametrize(("order", "expected"), [("top", "ideas"), ("hot", "ideas"), ("new", "descriptive")])
def test_reddit_net_scores_and_historical_sort(order, expected):
    rows = [_post(i, platform="reddit", metrics_then={"likes": i - 2}) for i in range(1, 7)]
    result = _report(
        {"action": "get_user_posts", "at": "2026-12-13T00:00:00Z", "params": {"order": order}, "items": rows},
        metric="likes",
        platform="reddit",
    )
    assert result["mode"] == expected
    assert len(result["sample"]) == 6 and result["sample"][0]["value"] == -1
    if expected == "descriptive":
        assert result["median"] == 1.5


def test_no_negative_play_counts_and_no_baseline_from_top_videos():
    rows = [_post(i, metrics_then={"views": i - 2}) for i in range(1, 7)]
    result = _report(
        {
            "action": "get_user_posts",
            "at": "2026-12-13T00:00:00Z",
            "params": {"order": "click"},
            "items": rows,
        }
    )
    assert result["mode"] == "ideas"
    assert result["excluded"] == {"P1": "unknown_metric"}
