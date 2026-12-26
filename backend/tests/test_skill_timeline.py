"""Exercise the standalone skill with public examples and XHS parser output offline."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sociallens.digest import comment_digest
from sociallens.platforms.xiaohongshu.parsers import parse_get_comments

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/comment-insights/scripts/timeline.py"
EXAMPLES = ROOT / "docs/skills/examples"


def _run(*args, payload=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], input=json.dumps(payload), text=True, capture_output=True
    )


def test_xhs_overnight_release_and_replies():
    folder = EXAMPLES / "overnight"
    published = json.loads((folder / "get_user_posts.json").read_text())["data"]["items"][0]["publish_time"]
    proc = _run("--zone", "Asia/Shanghai", "--published", published, folder / "digests.json")
    proc.check_returncode()
    rows = json.loads(proc.stdout)["comments"]
    assert [(r["ref"], r["time"][11:16], r["order"]) for r in rows] == [
        ("T1", "01:15", "after"),
        ("T2", "01:12", "before"),
        ("T3", "01:14", "unknown"),
        ("T4", "01:20", "after"),
    ]
    assert {r["time"][:10] for r in rows} == {"2026-10-18"}
    assert "示例" not in proc.stdout and "粗剪" not in proc.stdout


@pytest.mark.parametrize(("first_likes", "refs"), [("0", ["T1", "O1"]), (None, ["O1", "O2"])])
def test_xhs_parser_to_local_date_including_others(first_likes, refs):
    # 2026-12-31 17:12 UTC, in both seconds and milliseconds.
    raw = {
        "data": {
            "comments": [
                {"note_id": "n", "id": "0", "content": "question", "create_time": 1798737120, "like_count": first_likes},
                {"note_id": "n", "id": "1", "content": "question", "create_time": 1798737120000},
            ]
        }
    }
    digest = comment_digest(parse_get_comments(raw)["items"], top_n=1)
    proc = _run("--zone", "Asia/Shanghai", payload=digest)
    proc.check_returncode()
    rows = json.loads(proc.stdout)["comments"]
    assert [r["ref"] for r in rows] == refs
    assert {r["time"] for r in rows} == {"2027-01-01T01:12+08:00"}


def test_ambiguous_times_and_dst_fold():
    # Identical wall-clock minutes during fall-back can be one hour apart.
    def sample(stats, stamp="2026-11-01 01:15"):
        return dict(stats=stats, top_comments=[{"time": stamp}], others=[])

    payload = [
        sample({"comment_time_offset": "-04:00"}),
        sample({"comment_time_offset": "-05:00"}),
        sample({}),
        sample({"time_note": "estimate", "comment_time_offset": "+00:00"}),
        sample({"comment_time_offset": "+00:00"}, None),
        sample({"comment_time_offset": "+00:00"}, "2 days ago"),
    ]
    proc = _run("--zone", "America/New_York", "--published", "2026-11-01T06:00:00Z", payload=payload)
    proc.check_returncode()
    rows = json.loads(proc.stdout)["comments"]
    assert [r["order"] for r in rows] == ["before", "after"] + ["unknown"] * 4
    assert [r["time"] for r in rows] == ["2026-11-01T01:15-04:00", "2026-11-01T01:15-05:00"] + [None] * 4
    assert _run("--published", "2026-10-18T01:14", payload=payload).returncode != 0
