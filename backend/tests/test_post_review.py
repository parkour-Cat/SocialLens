"""Reproduce post-publication reviews with anonymized analytics and local cache responses."""

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/platform-drafts/scripts/review_results.py"
EXAMPLES = ROOT / "docs/skills/examples/post-review"


def _example(mode):
    return json.loads((EXAMPLES / f"{mode}.json").read_text(encoding="utf-8"))


def _run(mode, payload, *args):
    return subprocess.run(
        [sys.executable, SCRIPT, mode, *args], input=json.dumps(payload), text=True, capture_output=True
    )


def _review(mode, payload, *args):
    proc = _run(mode, payload, *args)
    proc.check_returncode()
    assert "PRIVATE" not in proc.stdout + proc.stderr
    return json.loads(proc.stdout)


def test_more_opens_and_completions_but_fewer_completions_per_exposure():
    doc = _example("funnel")
    doc["A"]["account"] = doc["B"]["account"] = "PRIVATE"
    report = _review("funnel", doc)
    assert report["A"] == {"step_pct": 10, "goal_per_step_pct": 50, "goal_per_1000": 50}
    assert report["B"] == {"step_pct": 12.5, "goal_per_step_pct": 30, "goal_per_1000": 37.5}
    assert report["delta"] == {"step_pp": 2.5, "goal_per_step_pp": -20, "goal_per_1000": -12.5}
    assert report["change_check"] == "matched" and not report["unmatched"]


@pytest.mark.parametrize(
    ("field", "other"),
    [
        ("platform", "bilibili"),
        ("account", "other"),
        ("format", "video"),
        ("topic", None),
        ("hours", 24),
        ("hours", 0),
        ("source", "all"),
        ("traffic", "paid"),
        ("path", ["impressions", "opens", "saves"]),
    ],
)
def test_do_not_compare_different_or_unknown_scopes(field, other):
    doc = _example("funnel")
    doc["B"][field] = other
    report = _review("funnel", doc)
    assert report["unmatched"] == [field] and "delta" not in report
    assert report["B"]["step_pct"] == 12.5


def test_two_unknowns_do_not_establish_a_match():
    doc = _example("funnel")
    for variant in ("A", "B"):
        doc[variant].update(account=None, hours=None, traffic="mixed", source="unknown")
    doc["actual_changes"] = None
    report = _review("funnel", doc)
    assert set(report["unmatched"]) == {"account", "hours", "traffic", "source"}
    assert "delta" not in report and report["change_check"] == "unknown"


def test_actual_edits_differ_from_plan():
    doc = _example("funnel")
    doc["actual_changes"].append("title")
    report = _review("funnel", doc)
    assert report["change_check"] == "not_isolated"
    assert report["delta"]["step_pp"] == 2.5


def test_one_published_version_no_invented_control():
    doc = _example("funnel")
    del doc["A"]
    report = _review("funnel", doc)
    assert report["B"]["step_pct"] == 12.5
    assert "A" not in report and "delta" not in report
    assert report["change_check"] == "unknown"


def test_missing_counts_and_zero_are_different():
    doc = _example("funnel")
    doc["A"].update(step=0, goal=0)
    doc["B"].update(goal=None)
    result = _review("funnel", doc)
    assert result["A"] == {"step_pct": 0, "goal_per_step_pct": None, "goal_per_1000": 0}
    assert result["B"]["goal_per_1000"] is None
    assert result["delta"] == {"step_pp": 12.5, "goal_per_step_pp": None, "goal_per_1000": None}
    doc["A"].update(base=0)
    assert all(x is None for x in _review("funnel", doc)["A"].values())


@pytest.mark.parametrize(
    "update",
    [
        {"base": False},
        {"step": 801},
        {"goal": 81},
        {"goal": -2},
        {"base": 10, "step": None, "goal": 11},
        {"base": 10.0},
        {"goal": "PRIVATE"},
        {"unknown": "PRIVATE"},
    ],
)
def test_invalid_funnel_counts_or_columns_fail_without_echo(update):
    doc = _example("funnel")
    doc["A"].update(update)
    result = _run("funnel", doc)
    assert result.returncode == 2 and "PRIVATE" not in result.stdout + result.stderr


def test_history_each_metric_uses_its_own_observation_times():
    doc = _example("history")
    doc["data"]["id"] = "PRIVATE"
    doc["data"]["snapshots"].reverse()
    report = _review("history", doc)
    assert not report["possibly_truncated"]
    assert "delta" not in report
    data = report["metrics"]
    assert data["views"]["net"] == 340 and data["views"]["seconds"] == 26 * 3600
    assert data["views"]["observations"] == 2
    assert data["likes"]["net"] == 16 and data["likes"]["decreased"]
    assert data["comments"]["last"] == 4 and data["comments"]["net"] is None
    assert data["collects"]["seconds"] is None and "shares" not in data


def test_history_api_round_trip_does_not_fill_gaps(app, client):
    db = app.state.sl.db
    for metrics in [{"views": 10, "likes": 1}, {"likes": 3}, {"likes": 3}, {"views": 14, "likes": 2}]:
        db.upsert_items("posts", "bilibili", [{"id": "PRIVATE", "platform": "bilibili", "metrics": metrics}])
    doc = client.get("/api/v1/items/posts/bilibili/PRIVATE/history").json()
    result = _review("history", doc)
    assert len(doc["data"]["snapshots"]) == 3
    assert result["metrics"]["views"]["observations"] == 2
    assert result["metrics"]["views"]["net"] == 4
    assert result["metrics"]["likes"]["decreased"]


def test_full_history_can_be_truncated_and_drop_is_reported():
    data = _example("history")["data"]
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    data["snapshots"] = [
        {"at": (start + timedelta(minutes=i)).isoformat(), "metrics": {"likes": 199 - i}} for i in range(200)
    ]
    result = _review("history", data)
    assert result["possibly_truncated"] and result["metrics"]["likes"]["net"] == -199


def test_missing_data_ambiguous_dates_conflicting_samples_and_errors():
    doc = _example("history")
    data = doc["data"]
    assert _review("history", dict(data, snapshots=[]))["metrics"] == {}
    assert _run("history", dict(doc, success=False)).returncode == 2
    assert _run("history", dict(data, kind="users")).returncode == 2
    first = data["snapshots"][0]
    data["snapshots"].append(dict(first, at="2026-12-08T11:00:00+08:00"))
    assert _review("history", doc)["metrics"]["views"]["observations"] == 2
    data["snapshots"][-1]["metrics"] = {"views": 200}
    assert _run("history", doc).returncode == 2
    data["snapshots"][-1]["at"] = "2026-12-08T11:00:00"
    assert _run("history", doc).returncode == 2


@pytest.mark.parametrize("unknown", ["—", "-", "--", "待确认"])
def test_placeholder_identity_does_not_enable_comparison(unknown):
    doc = _example("funnel")
    doc["A"]["account"] = doc["B"]["account"] = unknown
    assert _review("funnel", doc)["unmatched"] == ["account"]


def test_mixed_source_totals_left_out_of_funnel_do_not_become_zero():
    doc = _example("funnel")
    doc.update(actual_changes=["cover", "title"])
    doc["A"].update(goal=None)
    doc["B"].update(goal=None, hours=24)
    result = _review("funnel", doc)
    assert result["change_check"] == "not_isolated"
    assert "delta" not in result and result["unmatched"] == ["hours"]
    assert result["A"]["goal_per_step_pct"] is result["B"]["goal_per_1000"] is None


def test_only_observed_points_in_requested_first_day():
    doc = _example("history")
    result = _review("history", doc, "--start", "2026-12-08T09:00:00+08:00", "--hours", "24")
    assert result["window"]["through_utc"] == "2026-12-09T01:00:00+00:00"
    assert result["window"]["selected"] == 2
    assert result["metrics"]["views"]["net"] is None
    assert result["metrics"]["views"]["decreased"] is None
    assert "comments" not in result["metrics"]
    assert result["metrics"]["likes"]["net"] == 18
    assert result["metrics"]["likes"]["seconds"] == 8 * 3600


def test_window_inclusive_and_instant_order_normalized():
    doc = _example("history")
    report = _review("history", doc, "--start", "2026-12-08T19:00:00+08:00", "--hours", "18")
    assert report["metrics"]["likes"]["net"] == -2
    assert report["metrics"]["views"]["observations"] == 1
    assert report["metrics"]["views"]["last"] == 520
    assert report["metrics"]["likes"]["decreased"]


@pytest.mark.parametrize(
    "args",
    [
        ["--start", "2026-12-08T09:00:00+08:00"],
        ["--hours", "24"],
        ["--start", "2026-12-08T09:00:00", "--hours", "24"],
        ["--start", "2026-12-08T09:00:00+08:00", "--hours", "-1"],
    ],
)
def test_refuse_ambiguous_or_incomplete_windows(args):
    assert _run("history", _example("history"), *args).returncode == 2
