"""Regression checks for analyzing bundled examples without a backend or personal data."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from sociallens import skill_catalog
from sociallens.research.report import analyze

ROOT = Path(__file__).resolve().parents[2] / "skills"


def interpret(skill, script, payload=None):
    folder = ROOT / skill
    command = [sys.executable, "-I", "-X", "utf8", str(folder / "scripts" / script)]
    if payload is None:
        command.append(str(folder / "examples/demo.json"))
    result = subprocess.run(command, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                            timeout=12, check=True)
    return json.loads(result.stdout)


def test_topic_evidence_is_local_to_each_post_and_preserves_failures():
    data = skill_catalog.example("sociallens-topics")
    first = data["material"]["results"][0]["reports"][0]
    assert first == analyze(skill_catalog.example("comment-insights")["material"], ["SRT"])
    result = interpret("sociallens-topics", "evidence.py")
    assert result == interpret("sociallens-topics", "evidence.py", {"data": data})
    assert len(result["posts"]) == 2
    bili, youtube = result["posts"]
    candidates = bili["themes"][0]
    assert candidates["by_account"] == {"A1": ["T1", "O1"], "A3": ["T3"]}
    assert candidates["replies"] == ["O2"] and candidates["opposition"] == ["T2"]
    assert youtube["themes"][0]["by_account"]["A1"] == ["T1"]
    assert youtube["themes"][0]["unknown_author"] == ["T3"]
    assert "small_sample" in bili["limitations"] and not bili["complete"]
    assert result["failures"] == [{"platform": "douyin", "code": "captcha_required"}]


def test_topic_evidence_rejects_broken_references_and_repeated_posts():
    raw = skill_catalog.example("sociallens-topics")["material"]
    group = raw["results"][0]
    source = group["reports"][0]
    source["themes"][0]["support"] += ["T1", "O404"]
    source["themes"][0]["opposition"].append("T404")
    group["reports"].append(source)
    group["failures"].append({"post_id": "bad", "code": "not_found"})
    result = interpret("sociallens-topics", "evidence.py", raw)
    assert len(result["posts"]) == 2 and result["duplicates"] == 1
    theme = result["posts"][0]["themes"][0]
    assert theme["by_account"]["A1"] == ["T1", "O1"]
    assert theme["unresolved"] == ["O404", "T404"] and theme["opposition"] == ["T2"]
    assert result["failures"][0] == {"platform": "bilibili", "post_id": "bad", "code": "not_found"}


def test_tracking_distinguishes_baseline_deltas_newly_seen_and_failures():
    report = interpret("sociallens-tracking", "changes.py")
    raw = skill_catalog.example("sociallens-tracking")
    assert report == interpret("sociallens-tracking", "changes.py", {"data": raw})
    assert report["first_page_only"] and report["changed_posts"] == 1
    a, b, c = report["checks"]
    assert a["baseline"] and not a["newly_seen"] and not a["changes"]
    assert c["error"] == "captcha_required" and not c["changes"]
    assert b["newly_seen"][0]["publish_time"] < a["checked_at"]
    assert len(b["changes"]) == 1
    change = b["changes"][0]
    assert change["previous_at"] == a["checked_at"] and change["id"] == "demo-b1"
    assert change["delta"] == {"likes": 8, "views": -10}
    assert change["missing_metrics"] == ["comments"]


def test_tracking_keeps_separate_intervals_ignores_fake_changes_and_empty_checks():
    raw = skill_catalog.example("sociallens-tracking")["material"]
    failed, latest, baseline = raw["runs"]
    extra = {"id": "demo-b1", "state": "changed", "metrics": {"likes": 130, "comments": 12},
             "previous_at": latest["checked_at"], "delta": {"likes": 2, "comments": 12, "unknown": -200}}
    raw["runs"] = [baseline, {**failed, "items": [extra], "error": None}, latest]
    result = interpret("sociallens-tracking", "changes.py", {"data": raw})
    assert result["changed_posts"] == 1
    assert result["checks"][-1]["changes"][0]["delta"] == {"likes": 2}
    raw["runs"] = [{"checked_at": "2026-01-01", "items": []}, failed]
    result = interpret("sociallens-tracking", "changes.py", raw)
    assert result["changed_posts"] == 0 and result["checks"][0]["count"] == 0
