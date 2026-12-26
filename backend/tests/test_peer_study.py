"""Offline checks for the post lists used by platform-drafts before writing."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/platform-drafts/scripts/compare_posts.py"
EXAMPLES = ROOT / "docs/skills/examples/peer-study"


def _run(payload, *args, source="creator", platform="bilibili", metric="views"):
    return subprocess.run(
        [
            sys.executable,
            SCRIPT,
            "--source",
            source,
            "--platform",
            platform,
            "--metric",
            metric,
            "--as-of",
            "2026-12-13",
            *args,
        ],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
    )


def _report(*args, **kwargs):
    proc = _run(*args, **kwargs)
    proc.check_returncode()
    return json.loads(proc.stdout)


def _list():
    return {
        "items": [
            dict(
                id=f"post-{i}",
                platform="bilibili",
                type="video",
                author={"id": "creator"},
                publish_time="2026-12-08T12:00:00+08:00",
                metrics={"views": i},
            )
            for i in range(6)
        ]
    }


def test_example_uses_original_positions_after_topic_selection_and_dedup():
    payload = json.loads((EXAMPLES / "creator.json").read_text())
    d = _report(payload, "--rows", "1", "3", "4", "5", "6", "7", "8", "9", "10")
    assert d["selected"] == 9 and len(d["sample"]) == 5
    assert d["excluded"] == {
        "P6": "duplicate",
        "P8": "unknown_metric",
        "P9": "outside_window",
        "P10": "unknown_date",
    }
    assert d["mode"] == "descriptive" and d["median"] == 800
    assert d["high"] == "P3" and d["typical"] == "P1"


def test_selected_popular_undated_cards_are_not_a_baseline():
    payload = json.loads((EXAMPLES / "popular.json").read_text())
    d = _report(payload, platform="xiaohongshu", metric="likes", source="popular")
    assert not d["sample"] and set(d["excluded"].values()) == {"unknown_date"}
    assert d["mode"] == "ideas" and "median" not in d


@pytest.mark.parametrize("source", ["popular", "curated", "search"])
def test_even_clean_curated_samples_only_support_ideas(source):
    d = _report(_list(), source=source)
    assert d["reason"] == "selected_feed" and "high" not in d


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"author": {"id": "unrelated"}}, "unmatched_author"),
        ({"author": {"name": "creator", "id": "creator"}}, "unmatched_author"),
        ({"author": None}, "unmatched_author"),
        ({"type": "image"}, "unmatched_format"),
        ({"raw": {"shorts": True}}, "unmatched_format"),
    ],
)
def test_unmatched_records_do_not_form_a_comparison(change, reason):
    payload = _list()
    payload["items"][0].update(change)
    d = _report(payload)
    assert d["reason"] == reason and "high" not in d


def test_even_count_median_includes_zero_and_does_not_echo_text():
    payload = _list()
    payload["items"][0].update(
        raw={"xsec_token": "PRIVATE"}, content="PRIVATE", title="PRIVATE", url="PRIVATE"
    )
    proc = _run(payload)
    assert "PRIVATE" not in proc.stdout + proc.stderr
    d = json.loads(proc.stdout)
    assert d["median"] == 2.5 and d["typical"] == "P3"
    assert d["sample"][0]["value"] == 0


def test_days_use_utc_and_reject_estimates_and_missing_or_future_dates():
    payload = _list()
    rows = payload["items"]
    rows[0]["publish_time"] = "2026-11-14T07:59:59+08:00"
    rows[1]["publish_time"] = "2026-11-14T08:00:00+08:00"
    rows[2]["publish_time"] = "2026-12-14T00:00:00+00:00"
    rows[3]["raw"] = {"published_text": "5 days ago"}
    rows[4]["publish_time"] = "2026-12-12 08:00"
    rows[5]["metrics"]["views"] = True
    d = _report(payload)
    assert d["sample"] == [{"ref": "P2", "day_utc": "2026-11-14", "value": 1}]
    assert d["reason"] == "small_sample"


def test_inadequate_contrast():
    payload = _list()
    for row in payload["items"][2:]:
        row["metrics"]["views"] = 3
    assert _report(payload)["reason"] == "weak_contrast"


def test_rejects_errors_invalid_rows_and_mixed_platforms():
    assert _run({"items": [], "error": {"code": "rate_limited"}}).returncode == 2
    assert _run(_list(), "--rows", "0").returncode == 2
    assert _run(_list(), "--rows", "7").returncode == 2
    assert _run(_list(), "--days", "0").returncode == 2
    payload = _list()
    payload["items"][0]["platform"] = "xiaohongshu"
    assert _run(payload).returncode == 2


def test_late_bv_aid_mapping_cannot_inflate_a_small_sample():
    payload = _list()
    first, second, third = payload["items"][:3]
    first["id"] = "BVExample"
    second["id"] = "av123"
    third.update(id="BVExample", raw={"aid": 123})
    result = _report(payload)
    assert result["reason"] == "small_sample" and len(result["sample"]) == 4
    assert result["excluded"] == {"P2": "duplicate", "P3": "duplicate"}


def test_bad_copy_does_not_hide_first_measurable_duplicate():
    payload = _list()
    rows = payload["items"]
    rows.insert(0, dict(rows[5], metrics={"views": None}))
    result = _report(payload)
    assert result["median"] == 2.5 and result["high"] == "P7"
    assert result["excluded"] == {"P1": "unknown_metric"}
