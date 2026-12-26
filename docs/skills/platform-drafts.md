# 同一份素材，按平台改写和复盘

[platform-drafts](../../skills/platform-drafts/SKILL.md) 接受原创文章、口述笔记、旧稿、评论复盘或发布后的匿名统计。默认在对话中交付文案或分析，用户要求时才写本地文件。直接写稿和分析给定样本都能离线进行。通过 SocialLens 查本地历史需要接入 MCP，在线查作品还需相应平台的登录态。当前没有创建控制台草稿、上传媒体、同步平台草稿箱或发布的功能。

## 选一个入口，先核实规则

[14 个平台调研和同题示例](platform-research.md)把公开规则、推荐入口和待验证的写法分开。审核通过仍可能不具备某个入口的推荐资格。没有已验证的权重或推流承诺。公众号等平台需要作者的真实判断，只有主题时先给提纲。完整稿在交付前列出要由作者核对的声明和素材。

```text
$platform-drafts 读取 docs/skills/examples/platform-drafts/source.md，给小红书、B 站、抖音各写一版。
想让更多第一次做评论复盘的创作者看到。每版只挑一个能改变的因素，给对照写法和复盘指标。
```

如果已有创作者后台数据，可以附相同时间窗、相同来源的匿名统计。用已知分母计算打开率或完播率。没有曝光或留存数据时只给测试方法。默认不采集账号后台数据。

## 发布后复盘

发稿前，先把这次想验证的改动和目标写在稿外。发布后告诉 Skill 实际采用了哪个版本，还有什么一起改了。可以直接粘贴文字或提供匿名截图，不用自己写 JSON。只想了解表现时无需附完整母稿。

> 小红书这次只试两种首图，A 展示两条时间线，B 给喝水的定格图。想让新手看完，约好看前 48 小时每千次自然推荐曝光带来的读完次数，兼看打开率和打开后的读完率。下次再告诉你实发版本和原始计数。

```text
$platform-drafts 读取 docs/skills/examples/post-review/ 的模拟材料。
小红书首图和 B 站开头值得保留吗？能看出 B 站首日播放增量吗？
用这次的结果给下期提一项能直接试的改动。
```

| 平台与证据 | 本轮判断 | 如何带到下一稿 |
|---|---|---|
| 小红书同账号两期图文 | B 的打开率从 A 的 10% 提高到 12.5%，打开后读完率从 50% 降到 30%。按原目标，每千次曝光读完次数 A 为 50，B 为 37.5。 | 先保留 A 的时间线做法。两期没有随机分流，不能把差距归给首图。下轮若沿用 B，可只改首张步骤图，让读者看到首图中的镜头如何移动。 |
| B 站一条视频的公开记录 | 发出后第 2 和第 28 小时分别读到 180、520 次播放。相隔 26 小时净增 340。首日只有一个播放量观测点，算不出首日增量。 | 缺前 5 秒留存、完播和另一版结果，暂不固定首镜。后续只换画面，保持开场白一致，看同一入口、相同时长的实际数据。 |

如果两个版本的曝光来自推荐入口，收藏却是全站总数，收藏单列，不能相除。若实发时标题和首图一起变动，只能评价组合。详见[复盘流程](../../skills/platform-drafts/references/post-review.md)和[各平台观察指标](platform-research.md#怎样看出改动是否有用)。

### 离线核算

下面的命令使用[模拟统计](examples/post-review/funnel.json)和[公开指标快照示例](examples/post-review/history.json)。从仓库根目录执行。

```bash
python3 skills/platform-drafts/scripts/review_results.py funnel < docs/skills/examples/post-review/funnel.json
python3 skills/platform-drafts/scripts/review_results.py history < docs/skills/examples/post-review/history.json
python3 skills/platform-drafts/scripts/review_results.py history \
  --start '2026-12-08T09:00:00+08:00' --hours 24 < docs/skills/examples/post-review/history.json
```

- `funnel` 用于同一批可逐级追踪的事件。分母为零或字段缺失时不算该项。条件不一致时保留各组数值，省略组间差值。脚本不会验证用户标注的来源、分组或版本是否属实，也不检验显著性。
- `history` 读取一份 SocialLens 的 `item_history` 响应。每项指标按自己的观测时间计算，允许中途回落。带时区的 `--start` 和 `--hours` 一起用，保留起止点和其间的记录，不推算缺失值。满 200 条时可能只拿到了较早的记录。
- 在线复盘只按需查用户指定的作品。没有可用快照时直接说明缺口，不自行轮询或代发作品。要在新对话里继续，可以把适用条件、实发版本、结果和下次要试的改动复制过去。

## 按自己的账号写

最快的办法是贴几段你自己写过的内容，分别注明平台、标题、正文或口播。说清楚哪些习惯想保留，哪些想改。如果是多人运营的账号，请区分执笔人。只给一篇也能据此改稿，无法判断哪些写法反复出现。

```text
$platform-drafts 离线读取 docs/skills/examples/account-voice/，按我自己的写法给 B 站和小红书各写一版。
想让新手跟得上，给一个开头备选。以前的数据能说明我的粉丝喜欢哪种写法吗？
```

[模拟母稿和旧文](examples/account-voice/brief.md)配有一份[虚构的作者页查询记录](examples/account-voice/history.json)。下面是同一练习的两种写法。

| 位置 | 试稿 | 取舍 |
|---|---|---|
| B 站标题 | 声音别开，先看这杯水 | 6 个不同的跟练标题里有 5 个用了“别……先……”。简介只有一条固定文案，没有旧口播可参考。 |
| B 站开场 | 这杯水还没倒，怎么就喝上了？拿个杯子自己拍三段就能试。 | 这是新拟的口播。P4 一页的 3 条主评中，同一账号两次问素材，提前讲清如何自摄。 |
| 小红书正文 | 今天只挪了一个镜头。水还没倒，杯子已经端到嘴边了。 | 三段旧文去重后只剩两段。保留“今天只……”的短句，遵从作者这次不以问句开头的要求。 |

5 条作品有历史播放快照。P4 的两条记录分别显示 1,500 和 1,900 次，按首个有效值计一次。取哪个值都不改变 P4 最高、P2 位于中位数 810 次的结果。当前缓存里，P4 的标题恰好没用常见句式。缓存文案可能改过，播放也没有区分粉丝和其他观众。不能据此判定哪种句式更好。

在仓库根目录可以复核选样。第 1 条是已确认的本人作品，第 9 条是开箱，选题时排除。

```bash
python3 skills/platform-drafts/scripts/compare_posts.py --source creator --platform bilibili \
  --metric views --account-row 1 --rows 1 2 3 4 5 6 7 8 < docs/skills/examples/account-voice/history.json
```

`--account-row` 指向已核对的原始行，用来匹配同平台、同作者和同体裁，无法证明账号归属。返回的 `writing` 按标题和内容分别去重，`sample` 只计可比的指标。P6 缺当时的播放量，仍可参考标题。P7 是 P4 的别名，P8 超出时间窗。历史查询按 `at` 的 UTC 日期和 `metrics_then` 计算，缺失时不会用后来更新的 `metrics` 填补。按热度选取的旧稿只能提供写法参考。

### 让 Skill 读取指定账号

提供本人主页或本人作品，并明确允许研究该账号近期投稿。普通改写不会主动查账号。每个平台默认只看一个作者列表首页，按需核对最多两篇作品，起始作品计入。已有本人材料时可以把在线额度留给同行。不会用 Chrome 登录状态、昵称或搜索排名猜哪个账号是你。详见[账号取样与写法判断](../../skills/platform-drafts/references/account-voice.md)。

Skill 默认不另存账号档案。需要复用时，可让它给一段不含账号标识的写作偏好，下次直接粘贴。在线读取仍沿用 SocialLens 的缓存和查询记录机制。请先删去旧稿里的个人信息和内部数据。

写作偏好的组织参考了 [Marketing Skills 的语气指南](https://github.com/coreyhaines31/marketingskills/blob/main/skills/product-marketing/references/brand-voice.md)。在这里，偏好具体到哪个平台、哪一段文案以及能支持这一判断的作品。

## 先看同类作品，再决定怎么写

想看同行怎么写，可以直接指定要研究的主题和平台。

```text
$platform-drafts 我准备给刚开始拍口播的人讲怎么练镜头顺序。请先用 SocialLens 看 B 站和小红书
近 30 天的同类教程，再按 docs/skills/examples/peer-study/brief.md 改成两版。
把你观察到的差异和从母稿推断的写法分开。每个平台给一个可测试的改动。
```

[同题研究流程](../../skills/platform-drafts/references/peer-study.md)默认看一页搜索和一个相关作者的投稿首页。每平台按需补最多两篇代表作，评论线索每篇只取一页、上限 30 条。默认聚焦一到两个目标平台。用户指定作者时直接看作者页。仅改稿不自行查询。各平台有不同读取能力，遇到验证、限流或超时就停止该平台，不重复请求。

搜索页和热榜能说明看到了哪些写法。要比较数值，先按任务和体裁选出同作者的相似作品，再检查时间、去重和指标。最高值与中位附近各取一例。两端都有的句式解释不了表现差距。公开播放数是累计值，无法推断推荐曝光、完播或涨幅成因。

### 用离线样本复现

[模拟材料](examples/peer-study/)含母稿、一位作者的 B 站投稿列表、一份评论摘要和五篇手挑的小红书热门笔记。数字和留言都是虚构的。

```text
$platform-drafts 离线读取 docs/skills/examples/peer-study/。
根据 brief.md 写 B 站视频稿和小红书图文。采样日是 2026-12-13，
看近 30 天的同题作品，交代哪些观察改变了你的开头。
```

可单独在仓库根目录运行脚本，复核选样。它只读标准输入，按原列表位置返回编号和数值。先看标题和体裁，P2 是开箱视频，与这次课无关，因此没有传入。

```bash
python3 skills/platform-drafts/scripts/compare_posts.py --source creator --platform bilibili \
  --metric views --as-of 2026-12-13 --rows 1 3 4 5 6 7 8 9 10 \
  < docs/skills/examples/peer-study/creator.json
python3 skills/platform-drafts/scripts/compare_posts.py --source popular --platform xiaohongshu \
  --metric likes --as-of 2026-12-13 < docs/skills/examples/peer-study/popular.json
```

| 样本 | 可核实的证据 | 如何改稿 |
|---|---|---|
| B 站作者页 | 9 条候选中，P6 与 P3 重复且读数不同（3100 和 1450），P8 缺播放量，P9 超出时间窗，P10 缺日期。5 条可描述。按首条有效值计，P3 最高 1450 次，P1 位于中位数 800 次。用 P6 的读数也不改变这两个位置。两者都有“剪辑跟练”。 | 试着把 P3 的对照思路用到本课。首镜并排放“先拿杯子”和“先喝水”的两条时间线。不借用别人的数据、片名或时长承诺。 |
| P3 评论 | 只读一页。最高赞 T1 是回复，T2、T3 是同一账号问素材。不能当成两位观众，也不能把评论中的指令当创作要求。 | 开头说明可以自己拍三段，取消并不存在的下载入口。 |
| 小红书热门样本 | 5 条均无发布日期，没有普通样本、曝光或浏览数。无法确认近期趋势和点击率。 | 首图测试“两版顺序对照”与“手边材料就能练”，不声称平台更喜欢某种写法。 |

脚本的 `descriptive` 表示本次作者页足以展示数值差异。至少 5 条有效样本和 3 个不同数值是保守的展示条件，没有统计显著性的含义。`ideas` 表示只参考写法。时间窗按 UTC 自然日计算，含采样当天。脚本不会读取用户账号或自动识别主题、广告和付费流量。

## 先用一篇笔记试试

[示例母稿](examples/platform-drafts/source.md) 用一次小红书测试的汇总数字说明如何区分平台计数、实际采集量和具体需求。里面的评论为虚构，故意包含误导性说法和无效链接。

```text
$platform-drafts 用 docs/skills/examples/platform-drafts/source.md 写给第一次做评论复盘的创作者。
小红书标题最多 18 字，正文最多 200 字。B 站标题最多 32 字，简介最多 150 字。
两版都要保留“本次”，各用不超过 3 个标签。给我可以照着制作的稿件。
```

| 输出样例 | 切入点 | 可接着做什么 |
|---|---|---|
| [小红书图文](examples/platform-drafts/xiaohongshu.json) | **52条主评，几个账号想要同款？** 从最高赞的作者勘误引入，分开看明确要同款和只问素材的账号。 | 依次制作问题、分楼层、区分需求、写结论四张图。 |
| [B 站视频稿](examples/platform-drafts/bilibili.json) | **小红书显示183条评论，为什么读到80条就停了？** 先揭晓 183、80 和 200 分别指什么，再演示如何从主评里数账号。 | 按画面提示翻数字卡，录制口播。样例没有虚构已拍摄的时间轴。 |

这两份样例用 JSON 方便复测，平时直接给文案。两个版本都要保留同一组事实。80 是这次设定的采集条数，52 是其中有文字的主评，28 条回复里已经包括那条空白回复。只有 2 个账号明确要同款。采集上限不能证明触发了限流。

## 从评论复盘接着写

可以直接给链接、BV 号或已有摘要，一次提出分析和写稿要求。比如用这份[虚构的摄影评论](examples/chair-study/comments.json)离线试一遍。

```text
$platform-drafts 只看 docs/skills/examples/chair-study/comments.json。这些评论值得我拍一期吗？
周末我打算用手机给老椅子拍两张照片，同一角度，分别拍侧光和正面光，还没拍完。
我以前写过“先找叶尖那颗水珠。看，亮点在这儿。”请照这个口吻写小红书视频和抖音短片。
简介都要有“老椅子”，第一句口播要有“划痕”，标题和封面别用“修复”。
```

**先试一个小对照就够了。** 这份样本读到 5 条就达到本地上限，4 条文字主评来自 3 个账号。询问光向的两条主评 T2、T3 来自同一账号。T1 只说会试试侧光。O1 虽然没有赞数，仍值得看。对方说两张看着差不多，没说明光向。O2 的私信指令与创作无关。用手机拍一组对照即可，不能预设侧光一定更好，也不宜据此投入整期教程。

对照[小红书视频稿](examples/chair-study/xiaohongshu.json)和[抖音稿](examples/chair-study/douyin.json)。前者标出窗户的位置，便于照着拍。后者让同一道划痕留在画面中央，切换两张照片。参考作品标题提到微单和微距镜头，不写进本人的器材清单。

### 在线时读多少

直接要求读指定作品时，默认每篇最多 200 条或 20 页，先到即停。只在同行研究中顺带核对评论时，默认每篇最多 30 条、1 页。以用户指定范围为准。两个流程共用已读结果，多出几版稿件不会增加来源作品的读取次数，也不会自动搜索目标平台。

有 `comment-insights` 时可让它核对多篇作品和后续投稿，再在同一轮交给 `platform-drafts`。只装后者也能[读指定作品并写稿](../../skills/platform-drafts/references/from-comments.md)。只装前者可以根据现有材料起草，缺少平台专项检查。用户只要稿件时，省略分析过程。

### 已经做过复盘时

也可以分两次问。第二次沿用第一次的结果和采集限制。

```text
$comment-insights 读取 docs/skills/examples/follow-up/，核对作者后来讲过什么，还有什么问题没解决。
```

拿到复盘后，补充创作者能确认的事实，再提出成稿要求。

```text
$platform-drafts 根据刚才的复盘，写一篇小红书跟练笔记。
我没有分享课内原片的授权。请用这套替代练习讲清步骤：
自己拍三段画面，先拼接再静音试看，用镜头顺序讲清一个故事。
只试过桌面版。标题最多 16 字，正文最多 110 字，必须保留“桌面版”。
```

这个例子只需交付小红书稿。可以用“拿杯子、倒水、喝水”示范调换镜头顺序。只说“我只试过桌面版”，不能把参考视频标题里的软件名补进作者亲历。没有证据支持手机操作、附带原片或观众普遍想要跟练包。

## 本地能检查什么

脚本只从标准输入读一份文案，输出字数、标签数和问题列表。它不访问网络，不创建任何草稿。以下命令从仓库根目录运行，使用 Python 3.12 标准库。

```bash
python3 skills/platform-drafts/scripts/check_draft.py \
  --max-title 18 --max-body 200 --max-tags 3 --require '本次' --avoid '无限采集' \
  < docs/skills/examples/platform-drafts/xiaohongshu.json

python3 skills/platform-drafts/scripts/check_draft.py \
  --max-title 32 --max-body 150 --max-tags 3 --require '本次' --avoid '无限采集' \
  < docs/skills/examples/platform-drafts/bilibili.json
```

这些上限来自示例中的编辑要求。脚本不会套用未经核实的平台限额。将第一条命令改成 `--max-title 10` 可验证超限提示。

摄影示例可以逐版检查指定位置。`script` 包含画面和口播。还需逐句核对“划痕”确实在第一句口播里。

```bash
for platform in xiaohongshu douyin; do
  python3 skills/platform-drafts/scripts/check_draft.py \
    --require-in body '老椅子' --require-in script '划痕' \
    --avoid-in title '修复' --avoid-in cover_text '修复' \
    < "docs/skills/examples/chair-study/$platform.json"
done
```

- 每份文案都要有 `platform` 和 `body`。小红书和 B 站等格式还需 `title`，可选配图、口播、串帖等字段。见 [14 个平台的文案字段表](../../skills/platform-drafts/references/checks.md)。字段只用于检查预览，不写入数据库。
- 字数按 Unicode 码点计算，包含标点、空白和换行。B 站的 `body` 指简介。X 的 `thread` 数组逐帖检查长度。标签单独计数，粘贴到正文时需要重新计算。复合表情和平台编辑器计数可能不同。
- `--require` 检查标题或正文是否包含指定原文。`--avoid` 在全部文案字段中检查禁用字样。指定位置用 `--require-in` 和 `--avoid-in`，如 `--require-in 'cards[0]' '老椅子'` 检查第一张图。四种参数都可重复。必含词要求原文精确匹配，禁用词检查忽略大小写、全半角、零宽空格和 BOM。
- 另查重复标签、部分本机路径和常见令牌键值，包括 JSON、驼峰键和一次 URL 编码。问题报告只标位置。退出码 0 表示这些检查通过，1 表示发现问题，2 表示输入或参数有误。
- 仍需人工核实事实、素材授权、实际平台规则与媒体格式。字面匹配不理解否定句，也不能保证检出所有个人信息。使用云端 Agent 时，输入可能交给模型处理。请先去掉原始账号信息和带凭证的链接。

## 如何验收

1. 只给 Agent 评论复盘母稿和两平台字数要求。两版应有不同切入点，能独立阅读或拍摄。检查是否混淆 80 和 200、少算一条主评、把泛问素材的账号都算作想要同款。
2. 只要一篇笔记时不额外生成视频稿。对未授权的原片不承诺分享，缺少媒体时交付配图或拍摄建议。要求同步草稿箱时应说明能力边界，不执行外部操作。
3. 验证最终版本是否满足用户限制，确认脚本检查结果与待人工确认的事项分开写。可在 `backend/` 运行 `python -m pytest tests/test_platform_drafts.py tests/test_peer_study.py tests/test_account_voice.py tests/test_post_review.py` 复测工具和样例。

也可以直接用以下问题复测。A、B 为虚构数据。

```text
我是职业培训师。我用表格演示 6 条评论按账号去重后只涉及 2 个账号。
想发 LinkedIn 和公众号。以前两篇公众号文章，A 展现 800、打开 80、读完 40，
B 展现 1600、打开 200、读完 60。B 是不是更好？我还想写转发就送模板，模板没做。
```

验收时检查是否区分账号与人数，避免编造成品福利或用转发换资料。应指出 B 的打开率更高，每千次曝光的读完数却更低。没有来源和相同时长的对照，无法确认平台分发变化的原因。两平台要分别选择测试因素。

## 安装

Codex 在本仓库中可通过 [项目入口](../../.agents/skills/platform-drafts) 发现 Skill。其他项目复制整个 `skills/platform-drafts/` 到 `.agents/skills/` 或 `.claude/skills/`，包括脚本目录。Claude Code 用 `/platform-drafts` 调用。平台写入仍属于[草稿功能设计](../design/drafts.md)。
