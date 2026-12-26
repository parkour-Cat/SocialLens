"""An explicit zero is a valid platform count, even when another field is present."""

import pytest

from sociallens.platforms.kuaishou import parsers as kuaishou
from sociallens.platforms.youtube import parsers as youtube
from sociallens.platforms.zhihu import parsers as zhihu


@pytest.mark.parametrize(
    "primary, fallback, expected",
    [(0, None, 0), (0, 7, 0), (5, 0, 5), (None, 7, 7), (None, 0, 0), (None, None, None)],
)
def test_comment_counts(primary, fallback, expected):
    header = {"countText": primary, "commentsCount": fallback}
    assert youtube.parse_get_comments({"commentsHeaderRenderer": header})["total"] == expected

    counts = {"commentCount": primary, "commentCountV2": fallback}
    assert kuaishou.parse_get_comments({"data": {"visionCommentList": counts}})["total"] == expected

    page = {"total": primary, "paging": {"totals": fallback}}
    assert zhihu.parse_get_comments(page)["total"] == expected


def test_youtube_keeps_first_readable_header_even_if_zero():
    headers = [
        {"commentsHeaderRenderer": {"countText": {"simpleText": "0 comments"}}},
        {"commentsHeaderRenderer": {"countText": {"simpleText": "25 comments"}}},
    ]
    assert youtube.parse_get_comments({"headers": headers})["total"] == 0


def test_zhihu_comment_likes_keep_zero_before_vote_count_fallback():
    comments = [
        {"id": "a", "like_count": 0, "vote_count": 7, "child_comments": [{"id": "b", "like_count": 0}]},
        {"id": "c", "like_count": "0", "vote_count": 5},
        {"id": "d", "vote_count": 0},
        {"id": "e", "like_count": None, "vote_count": 3},
        {"id": "f"},
    ]
    rows = zhihu.parse_get_comments({"data": comments})["items"]
    assert [c["likes"] for c in rows] == [0, 0, 0, 0, 3, None]
