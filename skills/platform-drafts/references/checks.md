# 本地文案检查

在 Skill 目录下用 Python 3.12 标准库运行。每次向标准输入传一份 JSON，使用文件重定向或安全的标准输入，勿拼接母稿为命令。以下数字只是示例。只传用户明确要求的限制。

```bash
python3 scripts/check_draft.py --max-title 18 --max-body 200 --max-tags 3 --require '本次' --avoid '保证涨粉' < preview.json
python3 scripts/check_draft.py --require-in body '桌面版' --require-in script '自己拍' --avoid-in cover_text '速成' < video.json
python3 scripts/check_draft.py --require-in 'cards[0]' '老椅子' --avoid-in title '修复' --avoid-in cover_text '修复' < cards.json
```

- `platform` 使用下表 ID。`body` 必填，视频填简介或配文，串帖填首帖。所有格式可附 `title`、`cover_text` 和字符串数组 `tags`。首列是本地预览约定，不能当成平台投稿规范。
- `cards` 为每张图的文字数组。视频 `script` 为包含画面、字幕及口播的字符串。`thread` 为不含首帖的后续帖字符串数组。把实际交付的文案都传入，备选标题或首屏替换对应字段后另检。

| 预览是否含标题 | 目标 | 可附内容 |
|---|---|---|
| 必填 | `xiaohongshu` | 图文用 `cards`，视频用 `script` |
| 必填 | `weixin_mp`、`toutiao` | `cards` |
| 必填 | `bilibili`、`youtube` | `script` |
| 必填 | `reddit` | 无额外字段 |
| 可选 | `douyin`、`kuaishou`、`tiktok`、`instagram` | `cards` 或 `script` |
| 可选 | `weixin_channels` | `script` |
| 可选 | `zhihu`、`linkedin` | `cards` |
| 可选 | `x` | `thread` |

按原文 Unicode 码点计数，含空格、换行与标点。话题单列。标题、正文与标签分别用 `--max-title`、`--max-body` 和 `--max-tags`，串帖的正文上限逐帖应用。

- `--require TEXT` 要求标题或正文含原文，`--avoid TEXT` 在所有文案中查禁用词。用户要求某一处必写或禁用时，改用 `--require-in FIELD TEXT` 或 `--avoid-in FIELD TEXT`。各项均可重复。
- FIELD 取 `title`、`body`、`cover_text`、`script` 或具体的 `'tags[0]'`、`'cards[0]'`、`'thread[0]'` 等。下标从 0 开始，使用引号防止 shell 展开。串帖首帖是 `body`，第二帖才是 `'thread[0]'`。合法位置缺失时，必写项不通过，禁用项不会报错。非法位置或平台不支持的字段属于输入错误。
- 必写词按原文精确匹配。判空、禁用词和标签去重在副本中忽略零宽空格和 BOM，并做 Unicode NFKC 规范化与大小写折叠。脚本只能检查整个 `script` 字符串，若要求某句必须由作者说出，另核对口播，画面提示中出现不算。
- 读取作品需要的导航参数只用于原调用，写稿前去掉带参数的私有链接和本机路径。检查器在副本上解码一次 URL 百分号编码，标出常见令牌键值和部分路径，只报位置。无法穷尽个人信息，仍需人工核对。

退出码 0 表示脚本检查通过，1 表示发现问题，2 表示输入不符。修订时先删赘语，保留限定词。不要把冲突条件悄悄删掉。脚本不检查事实、授权、发布声明、平台实时规范或实际推荐资格。没有运行时不能宣称检查通过。除非用户要求，不展示内部 JSON。
