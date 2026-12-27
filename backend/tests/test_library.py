"""The personal library consists of intentional saves, independent of temporary site caches."""

from fastapi.testclient import TestClient

from sociallens.main import create_app


def test_library_roundtrip_search_and_survives_restart(settings):
    source = {"kind": "comment", "source_id": "c1", "post_id": "p1", "platform": "xiaohongshu",
              "url": "https://www.xiaohongshu.com/explore/p1?xsec_token=private#account",
              "title": "剪辑问题", "content": "怎么把字幕导出？", "tags": [" 选题 ", "选题"], "note": "录一段 FAQ"}
    with TestClient(create_app(settings)) as client:
        saved = client.post("/api/v1/library", json=source).json()["data"]
        item_id = saved["id"]
        assert saved["created"] and saved["tags"] == ["选题"]
        assert saved["url"] == "https://www.xiaohongshu.com/explore/p1"
        dup = client.post("/api/v1/library", json={**source, "note": "would overwrite"}).json()["data"]
        assert not dup["created"] and dup["id"] == item_id and dup["note"] == "录一段 FAQ"
        client.post("/api/v1/library", json={**source, "post_id": "p2", "tags": ["备查"]})
        assert client.get("/api/v1/library").json()["data"]["total"] == 2
    with TestClient(create_app(settings)) as client:
        for term in ("导出", "faq", "选题", "剪辑"):
            data = client.get("/api/v1/library", params={"q": term, "tag": "选题", "kind": "comment"}).json()["data"]
            assert data["total"] == 1 and data["items"][0]["id"] == item_id
            assert "private" not in str(data)
        url = f"/api/v1/library/{item_id}"
        assert client.patch(url, json={"note": "new note", "tags": ["done"]}).json()["data"]["content"] == source["content"]
        assert client.get("/api/v1/library?q=faq&tag=done").json()["data"]["total"] == 0
        assert client.get(url).json()["data"]["note"] == "new note"
        assert client.delete(url).json()["success"]
        assert client.get(url).status_code == 404
        assert client.get("/api/v1/library").json()["data"]["total"] == 1


def test_library_keywords_distinguish_notes_from_body_with_emoji(client):
    content = "工具📝" * 31 + "srt"
    client.post("/api/v1/library", json={"kind": "note", "title": "文件", "note": "iOS", "content": content})
    for q in ("", "ios", "文件"):
        row = client.get("/api/v1/library", params={"q": q}).json()["data"]["items"][0]
        assert row["match_start"] is None and row["snippet_start"] == 0
    row = client.get("/api/v1/library?q=SRT").json()["data"]["items"][0]
    assert row["match_start"] == len(content) - 3 and row["snippet"] == content[row["snippet_start"]:]


def test_long_transcript_has_search_context_and_bounded_reads(client):
    transcript = "示例" * 700 + "needle" + "文" * 4000
    url = "https://www.youtube.com/watch?v=video_1&feature=shared&token=secret"
    r = client.post("/api/v1/library", json={"kind": "transcript", "platform": "youtube", "post_id": "video_1",
                                            "title": "讲话", "url": url, "content": transcript})
    assert r.status_code == 200
    result = client.get("/api/v1/library?q=needle").json()["data"]["items"][0]
    assert "needle" in result["snippet"] and len(result["snippet"]) < 251
    assert result["match_start"] == 1400
    start = result["snippet_start"]
    read = client.get(f"/api/v1/library/{result['id']}", params={"start": start, "length": 220}).json()["data"]
    assert read["start"] == start and read["content"] == result["snippet"]
    assert result["url"] == "https://www.youtube.com/watch?v=video_1"
    portion = client.get(f"/api/v1/library/{result['id']}?start=1400&length=200").json()["data"]
    assert portion["content"].startswith("needle") and portion["next_start"] == 1600
    assert portion["content_length"] == len(transcript)
    assert client.get("/api/v1/library?q=%25").json()["data"]["total"] == 0


def test_notes_and_reports_are_searchable_without_raw_data(client):
    for kind in ("note", "report", "post"):
        body = {"kind": kind, "platform": "x", "post_id": "p1", "title": kind, "content": "重要结论", "url": "javascript:alert(1)"}
        assert client.post("/api/v1/library", json=body).json()["data"]["url"] is None
        assert client.post("/api/v1/library", json={**body, "raw": {"headers": "sensitive"}}).status_code == 422
    assert client.get("/api/v1/library?q=结论&limit=2").json()["data"]["total"] == 3
    assert len(client.get("/api/v1/library?q=结论&limit=2&offset=2").json()["data"]["items"]) == 1
    assert client.post("/api/v1/library", json={"kind": "note", "title": " ", "content": "   "}).status_code == 422


def test_long_cross_site_report_round_trips_without_truncating_the_last_quote(client):
    text = "导出字幕的操作步骤\n" * 60000 + "最后一条原话"
    saved = client.post("/api/v1/library", json={"kind": "report", "title": "跨站剪辑", "content": text})
    assert saved.status_code == 200
    item_id = saved.json()["data"]["id"]
    hits = client.get("/api/v1/library", params={"q": "最后一条"}).json()["data"]
    assert hits["total"] == 1 and "最后一条原话" in hits["items"][0]["snippet"]
    assert "content" not in hits["items"][0]
    record = client.get(f"/api/v1/library/{item_id}").json()["data"]
    assert record["content"] == text and record["next_start"] is None
