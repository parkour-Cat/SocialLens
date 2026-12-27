"""Reports must link each claim to the original, scoped comment references."""

import json
from pathlib import Path

import pytest

from sociallens.digest import comment_digest
from sociallens.research.report import analyze


EXAMPLES = Path(__file__).resolve().parents[2] / "docs/skills/examples"


def test_repeat_requests_and_shared_names_do_not_inflate_demand():
    sample = json.loads((EXAMPLES / "accounts.json").read_text(encoding="utf-8"))
    report = analyze(sample)
    assert report["stats"]["top_level_accounts"] == 21
    assert report["stats"]["top_level_with_text"] == 25
    themes = {t["label"]: t for t in report["themes"]}
    color, subs = themes["调色"], themes["字幕导出"]
    assert (color["roots"], color["accounts"]) == (5, 1)
    assert (subs["roots"], subs["accounts"]) == (3, 3)
    assert subs["support"] == ["T6", "T7", "T8"]
    assert subs["action"] == "candidate" and color["action"] == "verify"
    assert report["themes"][0] == subs
    assert not report["limited"]
    assert report["collect"]["stopped_by"] == "no_more"
    assert "示例甲" not in json.dumps(report, ensure_ascii=False)
    assert sample["data"]["top_comments"][0]["author"] == "示例甲"


def _comment(cid, text, uid="", parent=None, likes=0):
    return {"id": cid, "author": {"id": uid, "name": "private"}, "content": text,
            "parent_id": parent, "likes": likes, "platform": "x"}


def test_small_sample_keeps_opposing_quotes_and_replies_without_counting_them_as_people():
    data = comment_digest([
        _comment("first", "能不能讲讲导出字幕？", "x"),
        _comment("second", "求字幕导出教程", "y", "first", 50),
        _comment("third", "不用再讲字幕导出了，已经学会了", "z"),
        _comment("fourth", "字幕怎么导出？", likes=None),
    ])
    report = analyze(data)
    t = report["themes"][0]
    assert report["limited"] and t["action"] == "verify"
    assert t["roots"] == 2 and t["accounts"] == 1 and t["unknown_accounts"] == 1
    assert len(t["support"]) == 3 and len(t["opposition"]) == 1
    quotes = {c["ref"]: c for c in report["quotes"]}
    assert quotes[t["opposition"][0]]["text"].startswith("不用再讲")
    assert quotes["T1"]["reply"] and quotes["T1"]["parent_ref"] in t["support"]
    assert "first" not in str(quotes) and "private" not in str(quotes)
    assert any(c["likes"] is None for c in quotes.values())


@pytest.mark.parametrize("reason", ["limit", "max_pages", "no_more", "error"])
def test_limitations_never_mean_complete_coverage(reason):
    rows = [_comment(str(i), "我也想看这样的教程", str(i)) for i in range(26)]
    data = comment_digest(rows, {"metrics": {"comments": 381260}})
    data["collect"] = {"stopped_by": reason, "status": "done", "complete": True, "pages": 1}
    out = analyze(data)
    assert out["limited"] and not any(t["action"] == "candidate" for t in out["themes"])
    assert out["collect"]["count_comparison"] == "below_reported"
    assert out["collect"]["complete"] is False
    assert out["stats"]["reported_total"] == 381260
    assert out["stats"]["top_level_with_text"] == 26


def example(name):
    return analyze(json.loads((EXAMPLES / (name + ".json")).read_text(encoding="utf-8")))


def test_tutorial_groups_the_same_request_in_different_words_without_inventing_accounts():
    report = example("tutorial")
    t = next(t for t in report["themes"] if t["label"] == "字幕导出")
    assert t["support"] == ["T4", "O1", "O2", "O3"]
    assert (t["accounts"], t["unknown_accounts"], t["action"]) == (0, 4, "verify")
    assert not any("T12" in t["support"] for t in report["themes"])  # "终于知道怎么分轨了"


def test_resolution_is_visible_next_to_the_request_without_adding_a_vote():
    report = example("small-thread")
    t = next(t for t in report["themes"] if t["label"] == "字幕导出")
    assert t["roots"] == 1 and t["support"] == ["T3"]
    assert "T2" in t["opposition"]
    assert report["stats"]["top_level_with_text"] == 2 and report["stats"]["replies"] == 19
    assert report["limited"]


def test_sync_counterexamples_and_crashes_are_not_mistaken_for_sync_requests():
    report = example("sync")
    t = next(t for t in report["themes"] if t["label"] == "同步")
    assert {"T1", "T3", "T4", "T5", "T6", "T8"} <= set(t["support"])
    assert {"T7", "T11", "T12"} <= set(t["opposition"])
    assert "T11" not in t["support"] and not set(t["support"]) & set(t["opposition"])
    assert "interrupted" in report["limitations"]


def test_each_question_keeps_its_own_punctuation_and_context():
    report = analyze(comment_digest([
        _comment("a", "模板很好用。快捷键？音量挺合适的。", "a"),
        _comment("b", "字幕已经解决了，想看调色教程。", "b"),
        _comment("c", "有快捷键清单吗", "c"),
        _comment("d", "How can I export captions? I love the templates.", "d"),
    ]))
    by_label = {t["label"]: t for t in report["themes"]}
    assert by_label["快捷键"]["roots"] == 2
    assert by_label["字幕"]["roots"] == 0
    assert by_label["调色"]["roots"] == 1 and by_label["字幕导出"]["roots"] == 1
    assert "模板" not in by_label and "音量" not in by_label


def test_focus_can_recover_new_subjects_but_a_mention_is_not_a_request():
    report = analyze(comment_digest([
        _comment("a", "Can you show the new HDR workflow?", "a"),
        _comment("b", "HDR 已经讲过了。", "b"),
        _comment("c", "以前就用 HDR 了。", "c"),
        _comment("d", "Could you add an HDR example?", "d"),
    ]), ["HDR", "hdr"])
    assert [t["label"] for t in report["themes"]] == ["HDR"]
    assert report["themes"][0]["roots"] == 2 and len(report["themes"][0]["opposition"]) == 1


def test_rephrasing_one_problem_in_two_clauses_does_not_create_a_second_topic():
    report = analyze(comment_digest([
        _comment("quiet", "地铁那段声音有点小，求讲讲音量控制。", "a"),
        _comment("loud", "音乐声音偏大，能调低一些吗？", "b"),
    ]))
    assert [t["label"] for t in report["themes"]] == ["音量"]
    assert report["themes"][0]["roots"] == 2 and report["themes"][0]["support"] == ["T1", "T2"]
