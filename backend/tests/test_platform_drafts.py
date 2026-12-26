"""Local editorial checks for the copy preview, without a backend or platform account."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sociallens.platforms import build_registry

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/platform-drafts/scripts/check_draft.py"
DRAFT = {"platform": "xiaohongshu", "title": "跟练🎬", "body": "本次\n演示", "tags": ["剪辑"]}


def _check(draft, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=json.dumps(draft, ensure_ascii=False),
        capture_output=True,
        text=True,
    )


def test_exact_editorial_limits_and_revision():
    limits = ("--max-title", "3", "--max-body", "5", "--max-tags", "1", "--require", "本次")
    ok = _check(DRAFT, *limits)
    assert ok.returncode == 0
    assert json.loads(ok.stdout)["counts"] == {"title": 3, "body": 5, "tags": 1}
    long = _check(dict(DRAFT, title="跟练🎬！", body="一次演示足够", tags=["剪辑", "＃剪辑"]), *limits)
    assert long.returncode == 1 and len(json.loads(long.stdout)["issues"]) == 5


@pytest.mark.parametrize("platform", ["xiaohongshu", "douyin"])
def test_chair_video_examples(platform):
    example = ROOT / f"docs/skills/examples/chair-study/{platform}.json"
    draft = json.loads(example.read_text(encoding="utf-8"))
    assert draft["platform"] == platform
    _check(
        draft,
        "--require-in", "body", "老椅子",
        "--require-in", "script", "划痕",
        "--avoid-in", "title", "修复",
        "--avoid-in", "cover_text", "修复",
    ).check_returncode()
    first_line = next(line for line in draft["script"].splitlines() if line.startswith("口播｜"))
    assert "划痕" in first_line


@pytest.mark.parametrize(
    ("platform", "extra"),
    [
        ("xiaohongshu", {"cards": ["练习", "免费送"]}),
        ("xiaohongshu", {"script": "画面｜桌面版演示\n口播｜免费送"}),
        ("bilibili", {"script": "口播台词中有免费送"}),
        ("bilibili", {"cover_text": "免费送"}),
        ("xiaohongshu", {"tags": ["免费送"]}),
    ],
)
def test_exclusions_cover_all_copy(platform, extra):
    result = _check(dict(DRAFT, platform=platform, **extra), "--avoid", "免费送")
    assert result.returncode == 1
    assert len(json.loads(result.stdout)["issues"]) == 1


@pytest.mark.parametrize(
    "leak",
    [
        "?xsec_token=DEMO_SECRET",
        "?xsecToken=DEMO_SECRET",
        '{"xsec_token":"DEMO_SECRET"}',
        "{'refreshToken': 'DEMO_SECRET'}",
        "https://example.invalid/users/post?xsec%5Ftoken%3DDEMO_SECRET",
        "https://example.invalid/home/post?xsecToken=DEMO_SECRET",
        "xsec_\u200btoken=DEMO_SECRET",
        "access_token%3DDEMO_SECRET",
        "/Users/DEMO_SECRET/file.png",
        "https://example.invalid/users/demo\n/home/DEMO_SECRET/file.png",
        "https://example.invalid/users/demo，/Users/DEMO_SECRET/file.png",
        "https://example.invalid/home/notes；/home/DEMO_SECRET/file.png",
        "file:///Users/DEMO_SECRET/file.png",
        r"C:\Users\DEMO_SECRET\notes.txt",
    ],
)
def test_sensitive_text_is_flagged_without_echo(leak):
    result = _check(dict(DRAFT, cards=[leak]))
    assert result.returncode == 1 and json.loads(result.stdout)["issues"]
    assert "DEMO_SECRET" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "change",
    [
        {"body": " "},
        {"body": "\u200b\ufeff"},
        {"tags": "话题"},
        {"title": None},
        {"cards": [None]},
        {"platform": "reddit", "script": "wrong format"},
        {"platform": "other"},
        {"unexpected": "DEMO_SECRET"},
    ],
)
def test_incomplete_or_unchecked_fields_are_not_silently_accepted(change):
    result = _check(dict(DRAFT, **change))
    assert result.returncode == 2 and "DEMO_SECRET" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("platform", "title_limit", "body_limit"),
    [
        ("xiaohongshu", "18", "200"),
        ("bilibili", "32", "150"),
    ],
)
def test_documented_previews(platform, title_limit, body_limit):
    path = ROOT / "docs/skills/examples/platform-drafts" / f"{platform}.json"
    draft = json.loads(path.read_text(encoding="utf-8"))
    assert draft["platform"] == platform
    result = _check(
        draft,
        "--max-title",
        title_limit,
        "--max-body",
        body_limit,
        "--max-tags",
        "3",
        "--require",
        "本次",
        "--avoid",
        "无限采集",
    )
    result.check_returncode()
    assert json.loads(result.stdout)["issues"] == []


@pytest.mark.parametrize("platform", build_registry().ids())
def test_preview_formats_cover_real_platform_ids_and_extra_copy(platform):
    draft = {"platform": platform, "body": "示例正文"}
    if platform in {"xiaohongshu", "bilibili", "toutiao", "youtube", "weixin_mp", "reddit"}:
        draft["title"] = "如何区分回复和主评"
    if platform in {"bilibili", "douyin", "weixin_channels", "kuaishou", "youtube", "tiktok"}:
        draft["script"] = "现场演示"
    elif platform == "x":
        draft["thread"] = ["补充背景", "现场演示"]
    elif platform == "reddit":
        draft["body"] = "现场演示"
    else:
        draft["cards"] = ["第一张", "现场演示"]
    good = _check(draft)
    assert good.returncode == 0 and json.loads(good.stdout)["counts"]["body"] == 4
    denied = _check(draft, "--avoid", "现场演示")
    assert denied.returncode == 1 and len(json.loads(denied.stdout)["issues"]) == 1


def test_thread_limit_per_post_not_total():
    draft = {"platform": "x", "body": "123", "thread": ["456", "7890"]}
    assert _check(draft, "--max-body", "4").returncode == 0
    over = _check(draft, "--max-body", "3")
    assert over.returncode == 1 and "thread[1]" in json.loads(over.stdout)["issues"][0]


def test_xhs_full_script_and_required_copy_use_the_right_location():
    draft = dict(DRAFT, title="只试过桌面版", script="画面｜杯子\n口播｜只试过桌面版")
    _check(draft, "--require", "桌面版", "--require-in", "script", "只试过桌面版").check_returncode()
    args = ("--require-in", "body", "桌面版", "--require-in", "script", "桌面版")
    result = _check(draft, *args)
    assert result.returncode == 1
    assert len(json.loads(result.stdout)["issues"]) == 1 and "body" in result.stdout
    assert "桌面版" not in result.stdout + result.stderr
    _check(dict(draft, body="只试过桌面版"), *args).check_returncode()


def test_scoped_rules_apply_to_one_card_tag_or_post():
    draft = dict(DRAFT, cards=["第一张", "第二张"], cover_text="开场")
    _check(
        draft,
        "--require-in",
        "cards[1]",
        "第二",
        "--require-in",
        "tags[0]",
        "剪辑",
        "--avoid-in",
        "cards[0]",
        "第二",
        "--avoid-in",
        "cover_text",
        "第二",
    ).check_returncode()
    failed = _check(draft, "--require-in", "cards[0]", "第二", "--avoid-in", "cover_text", "开场")
    assert failed.returncode == 1 and len(json.loads(failed.stdout)["issues"]) == 2
    thread = {"platform": "x", "body": "首帖", "thread": ["第二帖", "第三帖"]}
    _check(thread, "--require-in", "thread[0]", "第二帖").check_returncode()
    assert _check(thread, "--avoid-in", "thread[1]", "第三帖").returncode == 1


@pytest.mark.parametrize("field", ["script", "cover_text", "tags[2]", "cards[0]"])
def test_legal_but_absent_fields(field):
    result = _check(DRAFT, "--require-in", field, "DEMO_SECRET")
    assert result.returncode == 1 and field in result.stdout
    assert "DEMO_SECRET" not in result.stdout + result.stderr
    _check(DRAFT, "--avoid-in", field, "DEMO_SECRET").check_returncode()


@pytest.mark.parametrize("field", ["DEMO_SECRET", "body[0]", "platform", "cards", "cards[-1]", "thread[0]"])
def test_invalid_field_selector_is_not_echoed(field):
    result = _check(DRAFT, "--require-in", field, "DEMO_SECRET")
    assert result.returncode == 2 and "DEMO_SECRET" not in result.stdout + result.stderr


def test_normalization_does_not_change_original_copy_or_emoji_joiners():
    draft = dict(DRAFT, body="Ａ\u200bＢ", tags=["👩‍💻", "👩💻"])
    ok = _check(draft, "--require-in", "body", "Ａ\u200bＢ")
    ok.check_returncode()
    assert json.loads(ok.stdout)["counts"]["body"] == 3
    assert _check(draft, "--require-in", "body", "ＡＢ").returncode == 1
    assert _check(draft, "--avoid-in", "title", "ab").returncode == 0
    assert _check(draft, "--avoid-in", "body", "ab").returncode == 1
    assert _check(draft, "--avoid", "ab").returncode == 1
    assert _check(draft, "--avoid-in", "body", "\u200b").returncode == 2
    assert _check(dict(DRAFT, tags=["剪辑", "＃剪\u200b辑\ufeff"])).returncode == 1


def test_public_user_paths_and_credential_labels_are_not_private_data():
    draft = dict(
        DRAFT,
        body="资料见 https://example.org/users/demo 和 https://example.org/home/notes",
        script="不要把 xsec_token 带进稿件。",
    )
    _check(draft).check_returncode()


def test_script_reports_a_sensitive_parameter_without_echoing_it():
    result = _check(dict(DRAFT, script='口播｜演示\n字幕｜{"xsecToken":"DEMO_SECRET"}'))
    assert result.returncode == 1 and "script" in result.stdout
    assert "DEMO_SECRET" not in result.stdout + result.stderr


@pytest.mark.parametrize("option", ["--max-title", "--unknown-option"])
def test_bad_arguments_do_not_echo_user_supplied_text(option):
    result = _check(DRAFT, option, "DEMO_SECRET")
    assert result.returncode == 2 and "DEMO_SECRET" not in result.stdout + result.stderr
