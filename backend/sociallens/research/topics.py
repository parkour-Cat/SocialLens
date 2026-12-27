"""Compare the independent conversations under a search topic."""

from collections import defaultdict


def compare(keyword: str, results: list[dict], *, source: str) -> dict:
    # Never union or add account refs between different digests (including on the same site).
    grouped = defaultdict(list)
    for result in results:
        for report in result["reports"]:
            for theme in report["themes"]:
                grouped[theme["label"]].append({
                    "platform": report["platform"], "post_id": report["post"]["id"],
                    "support": theme["support"], "opposition": theme["opposition"], "roots": theme["roots"],
                })
    themes = []
    for name, sources in grouped.items():
        supporting = [s for s in sources if s["roots"]]
        if supporting:
            themes.append({
                "label": name, "sources": sources, "posts": len(supporting),
                "platforms": list(dict.fromkeys(s["platform"] for s in supporting)),
                "roots": sum(s["roots"] for s in supporting),
            })
    themes.sort(key=lambda t: (-len(t["platforms"]), -t["posts"], -t["roots"]))
    return {"keyword": keyword, "source": source, "results": results, "themes": themes[:12]}
