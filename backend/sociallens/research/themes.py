"""Explainable local grouping. A keyword match alone is not a request or a vote."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

# Common aliases improve grouping across languages. The open-vocabulary path below
# also keeps requests about subjects not in this list, without a remote classifier.
_ALIASES = [
    ("字幕导出", r"(?:字幕|srt).{0,12}(?:导出|保存|另存|下载|提取)|(?:导出|保存|另存|下载|提取).{0,12}(?:字幕|srt)|(?:export|download|save).{0,16}(?:caption|subtitle|srt)|(?:caption|subtitle|srt).{0,16}export"),
    ("字幕", r"字幕|subtitles?|captions?"),
    ("视频导出", r"视频导出|导出(?:的)?视频|(?:render|export).{0,8}video"),
    ("同步", r"同步|\bsync(?:ing|hroniz\w*)?\b"),
    ("时间戳", r"时间戳|时间标记|timestamps?"),
    ("背景音乐", r"背景音乐|\bbgm\b|background music"),
    ("调色", r"调色|色彩调整|color grad(?:e|ing)"),
    ("音量", r"音量|声音(?:太|偏|过|有点|有些)[大小低高轻响]|背景音(?!乐)|听不清|volume|too quiet|too loud"),
    ("快捷键", r"快捷键|keyboard shortcuts?"),
    ("模板", r"模板|templates?"),
    ("素材", r"素材|源文件|footage|source files?"),
    ("价格", r"价格|多少钱|费用|收费|免费|太贵|价钱|付费|price|pricing|cost|expensive"),
    ("续航", r"续航|耗电|电池|battery"),
    ("兼容性", r"兼容|支持哪些|(?:有|支持|能用).{0,4}(?:手机端|安卓版?|ios版)|compatib(?:le|ility)"),
    ("购买渠道", r"哪里买|在哪买|购买链接|购买渠道|where to buy"),
    ("地址", r"地址|在哪里拍|在哪拍|location"),
    ("尺码", r"尺码|选码|sizing"),
    ("安装", r"安装|install(?:ation)?"),
    ("配方", r"配方|配料|recipe|ingredients?"),
    ("退款", r"退款|退费|refund"),
    ("更新时间", r"更新频率|什么时候更新|多久更新|upload schedule"),
]
RULES = [(name, re.compile(pattern, re.I)) for name, pattern in _ALIASES]
PUSHBACK = re.compile(
    r"不(?:需要|用(?:再|讲|了)|必|想看|建议|同意|值得|喜欢|推荐)|没(?:必要|有必要)|别再|不要再|"
    r"已(?:经)?(?:有|讲|做|看|学会|解决)|早就(?:有|讲|做)|太多了|无需|反对|"
    r"\b(?:no need|don['’]t (?:want|need)|already (?:covered|exists)|disagree|please stop)\b", re.I,
)
RESOLVED = re.compile(
    r"(?<![没未不])(?:已(?:经)?解决|解决了|搞定了|修好了|没问题|正常(?:了|$)|后可以了|恢复了)|"
    r"\b(?:works (?:now|for me)|fixed it|solved it|already solved|no issues?)\b", re.I,
)
REQUEST = re.compile(
    r"[?？]|吗$|怎么|如何|为啥|为什么|有没有|能否|什么|哪里|哪儿|在哪|多少|能不能|可不可以|"
    r"希望|建议|想(?:要|看|学|知道|问|把|了解)|求|期待|想请教|请(?:问|教|出|讲|加)|需要|"
    r"找不到|不(?:会|懂|清楚|明白|能用|好用|成功|方便)|没(?:有找到|找到|法|听清|看懂|学会)|"
    r"报错|报\s*[45]\d\d|失败|闪退|卡顿|一直转圈|有点(?:卡|大|小|快|慢)|声音(?:偏|过|有些)[大小低高轻响]|太(?:贵|大|小|快|慢|难|复杂|暗)|"
    r"听不清|看不清|看不到|没反应|不支持|"
    r"\b(?:how|why|what|where|when|could you|can you|please|wish|need|want|can['’]t|cannot|doesn['’]t work|too expensive|too quiet|too loud|keeps crashing|fails to|not working)\b",
    re.I,
)
FILLER = re.compile(r"^(?:打卡|来了|路过|签到|支持|加油|学习了|已删除|已删|沙发|顶|赞|感谢|谢谢|哈哈+|666+|first|nice|thanks?|great|lol)$", re.I)
# Keep a question mark with its own clause, even when other sentences follow it.
SPLIT = re.compile(
    r"[。！!；;\n]|(?<=[?？])|(?<=没问题)[，,]|(?<=解决了)[，,]|"
    r"(?:但是|不过|而是|但我|[，,]\s*(?=不用|别再|不需要|已经|求|希望|请问|想看|能否|想要))"
)
_CUT = re.compile(
    r"什么|怎么|有没有|能不能|可以|想要|想看|想知道|希望|需要|教程|请问|建议|能否|请教|"
    r"如何|有没有|为什么|能讲讲|分享|一个|这个|一期|再出|视频|一下|讲讲|还是|真的|麻烦|"
    r"[你我他的吗呢啊吧和要是也了在就还很有都去求能下说做]+|[^a-z0-9\u4e00-\u9fff]+", re.I,
)
_STOP = set("what where when please need want about that this could would should have with more make your how can are for you the show like one".split())


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def fingerprint(value: str) -> str:
    return re.sub(r"\W+", "", normalized(value))


def substantive(value: str) -> bool:
    s = fingerprint(value)
    return len(s) > 1 and not FILLER.fullmatch(s) and not re.search(r"加(?:微信|群|vx)|私信领|点击主页领取", value, re.I)


def _terms(clause: str) -> list[str]:
    words = [w for w in _CUT.split(clause) if len(w) > 1 and w not in _STOP and not w.isdigit()]
    return words[:12]


def group_quotes(quotes: list[dict], focus: list[str]) -> list[dict]:
    """Count independent top-level requests. Replies and contrary evidence remain inspectable."""
    clauses = []
    freq: Counter = Counter()
    for quote in quotes:
        for raw in SPLIT.split(quote["text"]):
            clause = normalized(raw)
            if not substantive(clause):
                continue
            if PUSHBACK.search(clause) or RESOLVED.search(clause):
                side = "opposition"
            elif REQUEST.search(clause) and not re.search(r"(?:终于|已经)(?:知道|学会|明白|懂了)", clause):
                side = "support"
            else:
                continue
            words = _terms(clause)
            freq.update(set(words))
            clauses.append((quote, clause, side, words))

    grouped = defaultdict(lambda: {"support": {}, "opposition": {}})
    parent_topics = defaultdict(set)
    resolutions = []
    for quote, clause, side, words in clauses:
        names = [term for term in focus if normalized(term) in clause]
        if not names:
            names = [label for label, pattern in RULES if pattern.search(clause)]
            if "字幕导出" in names and "字幕" in names:
                names.remove("字幕")
        if quote["parent_ref"] and side == "opposition" and RESOLVED.search(clause):
            resolutions.append(quote)
            if not names:
                continue
        if not names and side == "opposition" and RESOLVED.search(clause):
            continue
        if not names and words:
            best = max(words, key=lambda w: (freq[w], min(len(w), 8)))
            names = [best[:24]]
        for label in names[:3]:
            group = grouped[label]
            group[side][quote["ref"]] = quote
            if side == "support" and not quote["reply"]:
                parent_topics[quote["ref"]].add(label)

    # A resolution can precede its parent in like order. Only inherit a single,
    # unambiguous subject, and never turn an answer into another request.
    for quote in resolutions:
        names = parent_topics[quote["parent_ref"]]
        if len(names) == 1:
            group = grouped[next(iter(names))]
            if quote["ref"] not in group["support"]:
                group["opposition"][quote["ref"]] = quote

    themes = []
    for label, sides in grouped.items():
        roots = [row for row in sides["support"].values() if not row["reply"]]
        accounts = {row["author_ref"] for row in roots if row["author_ref"]}
        themes.append({
            "label": label, "roots": len(roots), "accounts": len(accounts),
            "unknown_accounts": sum(not c["author_ref"] for c in roots),
            "support": list(sides["support"]), "opposition": list(sides["opposition"]),
            "distinct_texts": len({fingerprint(c["text"]) for c in roots}),
        })
    return themes
