"""Check the skills against real MCP and API responses with isolated data and fake sites.

    uv run --project backend --extra dev python scripts/e2e_skills.py
    # Add --python path/to/installed/python to verify a built release.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
from e2e_research import isolated_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def run(python: Path, *args, data=None):
    result = subprocess.run(
        [str(python), "-I", "-X", "utf8", *args], input=json.dumps(data), text=True,
        encoding="utf-8", timeout=45, check=True, capture_output=True,
    )
    return json.loads(result.stdout)


async def exercise(python, home, base, calls):
    # Use exactly the files delivered to an Agent. Do not touch the developer's skill folders.
    install = run(python, "-m", "sociallens.cli", "skill", "link", "--copy", "--target", "codex", "--home", str(home))
    assert install["success"] and len(install["data"]["results"]) == 5
    folder = home / ".codex/skills"
    params = StdioServerParameters(
        command=str(python), args=["-I", "-X", "utf8", "-m", "sociallens.mcp", "--port", base.rsplit(":", 1)[1]],
        env={"SOCIALLENS_DATA_DIR": str(home / "data"), "NO_PROXY": "127.0.0.1,localhost,::1"},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def tool(name, **kwargs):
            result = await session.call_tool(name, kwargs)
            assert not result.is_error, name
            return result.structured_content["data"]

        entries = (await tool("get_skill_example"))["skills"]
        assert {e["name"] for e in entries} == {f.name for f in folder.iterdir()}
        for entry in entries:
            sample = await tool("get_skill_example", skill=entry["name"])
            demo = folder / entry["name"] / "examples/demo.json"
            assert sample["synthetic"] and sample["material"] == json.loads(demo.read_text(encoding="utf-8"))
        assert not calls

        with httpx.Client(base_url=base + "/api/v1/", trust_env=False) as client:
            body = "字幕📝" * 2000 + "这是 sRt 导出样本。" + "素材" * 1000
            item = client.post("library", json={
                "kind": "transcript", "title": "示例字幕", "content": body, "note": "iOS",
            }).raise_for_status().json()["data"]
            hit = (await tool("search_library", q="SRT"))["items"][0]
            assert hit["id"] == item["id"] and hit["match_start"] == body.index("sRt")
            excerpt = await tool("get_library_item", item_id=hit["id"], start=hit["snippet_start"], length=220)
            assert excerpt["content"] == hit["snippet"] and "sRt" in excerpt["content"]
            assert (await tool("search_library", q="ios"))["items"][0]["match_start"] is None
            assert not calls

            account = client.post("tracking", json={"platform": "bilibili", "user_id": "123"}).raise_for_status().json()["data"]
            for _ in range(2):
                client.post(f"tracking/{account['id']}/check").raise_for_status()
        before = calls.copy()
        accounts = await tool("tracked_accounts")
        history = await tool("tracked_accounts", account_id=accounts[0]["id"], checks=3)
        observed = run(python, folder / "sociallens-tracking/scripts/changes.py", data=history)
        assert calls == before and observed["changed_posts"] == 1
        assert observed["checks"][1]["changes"][0]["delta"] == {"likes": 5}
        assert observed["checks"][1]["newly_seen"][0]["id"] == "second"

        sites = ["bilibili", "youtube"]
        topics = await tool("research_topics", keyword="导出字幕", platforms=sites, posts_per_platform=1,
                            focus=["字幕"], limit=10, max_pages=1)
        evidence = run(python, folder / "sociallens-topics/scripts/evidence.py", data=topics)
        assert [r["platform"] for r in evidence["posts"]] == sites
        for record in evidence["posts"]:
            theme = record["themes"][0]
            assert sum(len(refs) for refs in theme["by_account"].values()) == 1 and len(theme["opposition"]) == 1
            assert not theme["unresolved"] and not theme["unknown_author"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sl-skill-") as temp, isolated_server() as (base, calls):
        asyncio.run(exercise(args.python, Path(temp), base, calls))
    print("Five installed examples, library excerpts, tracking history and topic evidence passed on synthetic data.")
