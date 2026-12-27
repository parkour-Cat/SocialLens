<div align="center">

<img src="docs/assets/logos/bilibili.png" width="28" alt=""> <img src="docs/assets/logos/xiaohongshu.png" width="28" alt=""> <img src="docs/assets/logos/douyin.png" width="28" alt=""> <img src="docs/assets/logos/kuaishou.png" width="28" alt=""> <img src="docs/assets/logos/weixin_mp.png" width="28" alt=""> <img src="docs/assets/logos/youtube.png" width="28" alt=""> <img src="docs/assets/logos/x.png" width="28" alt=""> <img src="docs/assets/logos/reddit.png" width="28" alt=""> <img src="docs/assets/logos/zhihu.png" width="28" alt=""> <img src="docs/assets/logos/tiktok.png" width="28" alt=""> <img src="docs/assets/logos/instagram.png" width="28" alt=""> <img src="docs/assets/logos/linkedin.png" width="28" alt=""> <img src="docs/assets/logos/toutiao.png" width="28" alt="">

# SocialLens

**让 AI 看到你能看到的社交媒体。**

中文 | [English](README.en.md)

![platforms](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-14-0f766e) ![python](https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white) ![fastapi](https://img.shields.io/badge/FastAPI-REST-009688?logo=fastapi&logoColor=white) ![chrome](https://img.shields.io/badge/Chrome-MV3%20%E6%89%A9%E5%B1%95-4285f4?logo=googlechrome&logoColor=white) ![mcp](https://img.shields.io/badge/MCP-server-8a5cf6) ![local](https://img.shields.io/badge/%E5%8F%AA%E7%9B%91%E5%90%AC-127.0.0.1-555) ![license](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-PolyForm%20%E9%9D%9E%E5%95%86%E4%B8%9A-b45309)

</div>

在 Claude、Cursor 这类 AI 工具里说一句"分析一下这条视频的评论区"，它就能自己去 B 站、小红书、抖音、YouTube、X 等 14 个平台搜内容、翻评论、看主页，用的是你浏览器里已经登录的账号。你也可以在本地网页控制台里自己点着用，或者把它当成 REST 接口接进自己的脚本。不需要任何平台的 API key，账号凭证不会离开你的浏览器。

**首次使用**　[加载插件](#快速开始) → 点击“复制安装提示词” → 粘贴给这台电脑上的 Agent。连接后可以直接试“分析作品评论”。[安装与排查指南](INSTALL_AGENT.md) · [数据与权限说明](docs/extension-privacy.md)

![控制台：搜索页与详情抽屉](docs/assets/console-query.png)

> 仅供个人使用：用你自己的账号，看你自己能看到的内容。项目不做验证码识别、风控绕过和登录自动化；遇到验证码只报错并暂停队列，等你手动处理。

## 先试一项任务

按[快速开始](#快速开始)连上本机服务。点击插件，选一个任务，再点「虚构演示」→「复制演示提示词」，粘贴给你的 Agent。五份样本随安装包提供，无需登录社媒账号，也无需先建收藏或添加追踪。试完切回「我的任务」，按提示提供自己的素材。

| 想解决的问题 | 技能 | 使用自己的资料时 |
| --- | --- | --- |
| 这条视频里大家反复在问什么？ | [comment-insights](skills/comment-insights/SKILL.md) | 给作品链接、BV 号或已有评论摘要 |
| 只拍一条，哪个问题值得先讲？ | [sociallens-topics](skills/sociallens-topics/SKILL.md) | 提供关键词和平台，确认后抽样，逐篇引用原话和反例 |
| 这个账号最近发了什么，数据怎么变了？ | [sociallens-tracking](skills/sociallens-tracking/SKILL.md) | 只看已有追踪记录，区分首次看到的作品和实际发布时间 |
| 收藏的字幕和笔记能证明这个说法吗？ | [sociallens-library](skills/sociallens-library/SKILL.md) | 只查已保存的资料，区分原文、批注和同源报告 |
| 同一份素材怎么写成两版？ | [platform-drafts](skills/platform-drafts/SKILL.md) | 给素材和目标平台，先看草稿与待确认项，不自动发布 |

Agent 接入后也可直接说“请用 SocialLens 的内置样本演示账号变化复盘”。工具 `get_skill_example()` 会列出五个技能，`get_skill_example(skill="sociallens-tracking")` 只返回虚构练习题和材料。服务未运行时，默认按需启动模式下也能读样本。

## 一句话分析评论区

[安装](#快速开始)后，可以直接在[创作研究](#创作研究)里粘贴链接，查看需求、争议和选题依据。使用 Claude 时，也可以这样问。

```
分析一下这个视频的评论区，观众主要在聊什么 https://b23.tv/xxxxxxx
```

App 分享短链（b23.tv、xhslink.com、v.douyin.com 等）、网页地址和 BV 号都可以。`comment_digest` 默认每篇最多读 200 条记录或 20 页，先到即停。需要更大样本可指定 `limit=500, max_pages=40`。MCP 的评论摘要默认隐藏昵称，传入 `hide_authors=false` 可保留昵称。评论正文和链接仍可能包含个人信息。使用云端模型前，可用 `sociallens digest <链接> --hide-authors` 在本地预览。直接请求 HTTP 接口时用 `hide_authors=true` 隐藏昵称。

`pagination_exhausted=true` 只说明平台没给下一页。`count_comparison` 说明本次读取量与平台总数是否相符。只有读到末页、已知总数一致且未跳过记录时才标记 `complete=true`。即使数字相符，也不能保证每条回复都可见。

想知道一条高赞留言能否代表更多观众的需求，可以用 [comment-insights Skill](docs/skills/comment-insights.md)。它会同时查看高赞和其余留言，用原话和本次摘要中的编号标明依据。可先用[模拟评论](docs/skills/examples/tutorial.json)试跑，无需连接社媒平台。

```text
$comment-insights 读取 docs/skills/examples/tutorial.json。观众反复问什么？我下期应该讲什么？
$comment-insights 读取 docs/skills/examples/series/ 下的作品列表和评论摘要。哪几期有人问字幕导出？都在问 Mac 和 SRT 吗？
```

在 Codex 中用 `$comment-insights`，Claude Code 中用 `/comment-insights`。分析真实帖子需要[接入 MCP](#mcp)。已有的 MCP 提示词 `/mcp__sociallens__analyze_comments 链接` 也能独立分析单篇作品。

**其他几期也有人问吗？** 提供多条链接，或给一条作品链接并让 Skill 查同一作者的相关作品。自动选取时默认看作者作品列表第一页，含起始作品最多 3 篇。[跨作品核查](docs/skills/comment-insights.md#其他几期也有人问吗)会按作品去重，逐篇标明原话、样本量和采集限制。不同作品的账号编号不能合起来统计人数。

**作者后来讲过了吗？** 推荐选题前，Skill 会核对已有投稿列表，按留言时间区分新作发布前后的提问。比如作者发了素材网站推荐，旧课下仍有人求同款练习文件。可以先补跟练包，暂缓重拍。[试用后续投稿样本](docs/skills/examples/follow-up/)。

**评论很少时能判断什么？** 一条具体的报错就值得核实。若有文字的一级评论不足 20 条，或留言集中在同一账号、同一串对话或同一模板，Skill 和提示词会列出具体线索，省略情感比例和选题排名。20 条是保守的展示规则。多一句“路过”不会让选题更有依据。可以用[楼中楼样本](docs/skills/examples/small-thread.json)试试。

**5 条请求一定比 3 条更值得回应吗？** 在[同名与改名样本](docs/skills/examples/accounts.json)中，5 条调色请求来自同一账号，3 条字幕导出问题来自 3 个同名账号。摘要用仅本次有效的 `author_ref` 区分账号，缺失时只按留言条数描述。报告用原话、赞数和留言编号说明依据，默认省略昵称，结论只适用于本次样本。

除了评论区，同一套工具还能让 AI 跨平台搜同一个话题、看某个账号最近发了什么、追踪几条帖子的数据变化，也能把结果导出成 Excel 自己看。

## 从评论复盘到两版稿件

把你写好的文章或评论复盘交给 [platform-drafts](docs/skills/platform-drafts.md)。它按目标平台核对公开规则和推荐入口，提供[14 个平台的改写示例与效果复盘方法](docs/skills/platform-research.md)。小红书版给出标题、正文和分图文案，B 站版给出简介、分镜和口播。可以先用[同一份素材](docs/skills/examples/platform-drafts/source.md)试跑。

也可以直接把作品链接、BV 号或评论摘要和写稿要求放在同一句话里。所有版本共用一份评论样本。[摄影示例](docs/skills/platform-drafts.md#从评论复盘接着写)可离线试用，包含小红书视频和抖音短片的完整稿件。

```text
$platform-drafts 读取 docs/skills/examples/platform-drafts/source.md，写一篇小红书图文和一份 B 站视频稿。两版都要说清楚本次只读了 80 条的原因。
$platform-drafts 只看 docs/skills/examples/chair-study/comments.json，选个问题写成小红书和抖音视频稿。周末我打算用手机拍老椅子，同角度对比侧光和正面光，还没有结果。
```

想保留自己的口吻，可以给几篇旧稿，或指定自己的账号让它取样。[按账号改稿示例](docs/skills/platform-drafts.md#按自己的账号写)会把作者常用的写法、观众问的问题和作品表现分开看。只有旧标题时，口播会标明是新拟的。

想先看同行怎么写，可指定目标平台和时间范围做[同题研究](docs/skills/platform-drafts.md#先看同类作品再决定怎么写)。搜索用来发现题材，作者页用来对照同类作品。先试试[离线样本](docs/skills/examples/peer-study/)，查实时内容再[接入 MCP](#mcp)。

发布后，把实际用的版本和匿名统计交给它，看看[上次的改动值不值得保留](docs/skills/platform-drafts.md#发布后复盘)。只有公开指标时可以核对变化，无法据此计算曝光或留存。

Claude Code 中用 `/platform-drafts`。文案可按你的字数、标签和用词要求做本地检查。当前只交付分析和待审核稿件，未接入平台草稿箱，不会上传或发布。

## 适合做什么

**适合**：随手查和小规模研究。

- 搜一个关键词、翻一条帖子的评论、看某个账号的主页和作品，在控制台里点，或者让 Claude 之类的 AI 通过 MCP 去查。
- 同一个话题在几个平台上并排看。
- 跟踪少量帖子、账号的数据变化。首次读到非空指标和后续观测到指标变化时会保存快照。
- 给选题、竞品分析、内容研究攒素材，几百到几千条的量级。
- 把自己能看到的视频、图片下载下来留档。

**不适合**：

- 几万、几十万条的批量采集，或者长时间无人值守地跑。它只用你一个浏览器、一套账号，每个平台请求间隔 2–6 秒、10 分钟内最多新开 8–40 个页面，遇到验证码会停下来等你处理。
- 服务器或无界面环境：扩展必须跑在有界面的 Chrome 里。
- 多账号轮换、代理池，或者获取你自己账号看不到的内容。
- 商业用途（见[许可证](#许可证)）。

## 它是怎么工作的

Chrome 扩展在你已登录的标签页里拦截和执行站点自己的请求，把数据交给本地 FastAPI 后端；后端在 `127.0.0.1:17800` 上提供统一的 REST 接口、MCP server 和一个网页控制台。后端永远碰不到你的账号凭证。

![架构](docs/assets/architecture.png)

- **扩展尽量薄**：只做拦截和执行两件事。解析、归一化、存储、对外接口全在后端。
- **两种取数策略**：`call` 是在标签页里直接调站点接口（B 站、Reddit 这类接口不签名或签名可复现的平台）；`navigate` 是打开站点页面、只捕获站点自己发出的请求（小红书、抖音、Instagram 这类接口带不可复现签名的平台），翻页靠在同一个标签页里滚动或点击。
- **统一数据模型**：所有平台都归一化成 `SocialPost`、`SocialUser`、`SocialComment`、`MediaItem`，平台没有的字段填 null，原始字段放在 `raw` 里。
- **按平台限速**：每个平台一条队列，派发间隔加抖动，另有"10 分钟内最多新开 N 个页面"的配额，超出就在队列里等，不报错。
- **不动你的标签页**：扩展自己开的页面都放在一个独立的工作窗口里，每平台最多 3 个会话页，闲置 5 分钟回收。所有任务都只在这个窗口里的页面执行：你自己打开的页面（哪怕是同一个平台、正开着的）不会被拿来发请求，也不会被跳转、滚动或关闭，任务触发的验证码不会弹在你正在看的页面上。工作窗口第一次出现后会常驻（留一个说明页），后续任务只往里加标签页、不会再弹到前面；把它缩小或挪到副屏即可，位置会记住。不要最小化或完全遮住它，有些平台靠页面可见才能滚动翻页。

## 各平台能做什么

| 平台 | 搜索内容 | 搜索用户 | 帖子详情 | 评论 | 评论回复 | 用户资料 | 用户帖子 | 推荐流 | 热榜 | 下载 |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| <img src="docs/assets/logos/bilibili.png" width="16" alt=""> B 站 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ | ✓ |
| <img src="docs/assets/logos/xiaohongshu.png" width="16" alt=""> 小红书 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/douyin.png" width="16" alt=""> 抖音 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/kuaishou.png" width="16" alt=""> 快手 | ✓ | ✓ | ✓ | ✓ | – | ✓ | ✓ | ✓ | – | ✓ |
| <img src="docs/assets/logos/weixin_mp.png" width="16" alt=""> 公众号 | – | ✓ | ✓ | – | – | ✓ | 待验证 | – | – | ✓ |
| <img src="docs/assets/logos/weixin_channels.png" width="16" alt=""> 视频号 | – | – | – | – | – | – | – | – | – | – |
| <img src="docs/assets/logos/youtube.png" width="16" alt=""> YouTube | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/x.png" width="16" alt=""> X | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/reddit.png" width="16" alt=""> Reddit | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/zhihu.png" width="16" alt=""> 知乎 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/tiktok.png" width="16" alt=""> TikTok | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/instagram.png" width="16" alt=""> Instagram | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/linkedin.png" width="16" alt=""> LinkedIn | – | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | 未验证 |
| <img src="docs/assets/logos/toutiao.png" width="16" alt=""> 今日头条 | ✓ | – | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

打勾表示已实现。当前设备和账号能否读取，请看[功能验证](http://127.0.0.1:17800/ui/#/setup?tab=checks)。B 站、小红书、抖音和 YouTube 的搜索、详情、评论和翻页都有离线样本测试，其中包含合成数据。其他需要录制的用例在缺少样本时跳过。每个平台的接口映射、翻页方式、已知坑都记在 [docs/platforms/](docs/platforms/) 里。

几个平台的特别说明：

- **视频号** 网页端只有创作者后台和分享链接播放页，没有公域入口，只注册了骨架。
- **公众号** 的搜索和文章列表走公众号后台接口，要求你在 mp.weixin.qq.com 登录自己的公众号（个人订阅号即可）；文章列表接口容易被后台冻结。
- **LinkedIn** 新版网页是服务端驱动 UI，首页流、帖子详情、资料、人员搜索在标签页里调用老的 voyager 接口；作者动态、评论、回复靠老版页面捕获。内容搜索和热榜没有可用接口。
- **YouTube、Reddit、TikTok、今日头条** 不登录也能用公开内容。
- **YouTube、TikTok** 的视频下载交给 yt-dlp（可选依赖），其余平台后端直接下载。

## 快速开始

### 推荐使用浏览器插件和本机 Agent

适合能在浏览器所在电脑执行命令的 Codex、Claude Code、OpenClaw 等工具。只支持远程对话的聊天窗口无法代装本机服务。首次安装需要联网获取依赖。

1. 使用同版本试用包 `sociallens-local-v0.5.1.zip`，完整解压并保留文件夹。公开发布后可从 [Releases](https://github.com/parkour-Cat/SocialLens/releases) 获取。若还没有对应版本，请使用可信的本地包或下方源码方式。
2. 在 Chrome 打开 `chrome://extensions`，开启开发者模式，选择“加载已解压的扩展程序”，选解压目录中的 `extension` 文件夹。当前为手动加载版本。
3. 点击 SocialLens 图标，复制安装提示词，粘贴到本机 Agent。提示词可预览。保持浏览器打开，若 Agent 找不到安装包，告诉它解压目录。登录和验证码由你在浏览器完成。
4. 等待插件显示“已连接”。原会话看不到工具时，重新连接或新开 Agent 会话。[先试一项任务](#先试一项任务)，或点“打开工作台”。接入另一个 Agent 时点“配置 Agent”。

调用需要后台的工具时可按需启动服务。插件发现服务没有运行时会提供启动提示词，端口异常、版本落后或权限不匹配时也会给出指引。升级后让 Agent 再执行本客户端的 `agent setup`，它会补齐缺失的技能并更新未经修改的旧副本，保留你改过的文件。具体步骤见 [INSTALL_AGENT.md](INSTALL_AGENT.md)。

### 方式一：手动安装本机服务

1. 安装 [uv](https://docs.astral.sh/uv/)，从 [Releases](https://github.com/parkour-Cat/SocialLens/releases) 下载同一版本的后端 `.whl` 和扩展 `.zip`。在下载目录运行以下命令，把文件名换成实际下载的版本。

   ```bash
   uv tool install --python 3.12 ./sociallens-0.5.1-py3-none-any.whl
   sociallens desktop
   ```

   下载 YouTube / TikTok 视频时可在安装命令中加 `--with yt-dlp --with curl-cffi`。数据存在 `~/.sociallens/`。
2. 解压同版本扩展。从 0.1.1 起，发布包在控制台「状态」页的扩展未连接或不匹配提示中提供「下载配套扩展」。
3. 在 `chrome://extensions` 开启开发者模式，选择「加载已解压的扩展程序」，选解压后的文件夹。升级后重新加载扩展，确认「状态」页没有版本或功能缺失告警。使用主干源码时，请按方式二同时构建后端和扩展。

### 方式二：从源码运行

需要 Python 3.12 + [uv](https://docs.astral.sh/uv/)、Node 20+ + pnpm、Chrome。下载功能另需 ffmpeg 在 PATH 上。

```bash
# 1. 后端
cd backend
uv sync --extra dev            # 加 --extra download 装 yt-dlp（YouTube / TikTok 下载）
uv run sociallens              # 监听 127.0.0.1:17800

# 2. 扩展
cd ../extension
pnpm install
pnpm build                     # 产物在 extension/dist；开发时 pnpm watch
```

3. Chrome 打开 `chrome://extensions`，开启开发者模式，「加载已解压的扩展程序」选择 `extension/dist`。
4. 扩展会自动连上后端，点扩展图标看到绿点即成功，不需要填任何配置。
5. 打开 http://127.0.0.1:17800/ 进入控制台，或者直接调接口：

```bash
curl http://127.0.0.1:17800/api/v1/status
curl "http://127.0.0.1:17800/api/v1/bilibili/search?keyword=露营"
```

在哪个平台取数，就先在 Chrome 里登录哪个平台。`GET /api/v1/status` 会列出每个平台的登录状态和登录地址，扩展 popup 里未登录的平台有"去登录"链接。

扩展是靠 `extension/manifest.json` 里的 `key` 字段固定的扩展 ID 被后端认出来的（WebSocket 的 Origin 头，网页脚本改不了），所以零配置。如果你改了 manifest 导致 ID 变化，用环境变量 `SOCIALLENS_EXTRA_EXTENSION_IDS=<新ID>` 或把 `data/token` 的内容填进 popup 的高级设置。

## 安装与自检

使用插件安装后，点击图标即可看本机连接和各平台的状态。Agent 可运行 `sociallens agent check --client codex` 并在会话中调用 `status` 和 `list_platforms` 进一步确认。需要手动停止本流程启动的空闲服务时使用 `sociallens agent stop`。

若使用桌面启动方式，运行 `sociallens desktop`，服务就绪后会在默认浏览器打开[安装向导](http://127.0.0.1:17800/ui/#/setup)。如果已在运行，会复用本机服务。从源码启动时，在仓库根目录运行 `uv run --project backend sociallens desktop`。原有 `sociallens serve` 仍可单独启动服务。

**验证一次实际读取。** 在[功能验证](http://127.0.0.1:17800/ui/#/setup?tab=checks)粘贴一条有多页评论的作品链接，可选填搜索关键词。每次最多发起四次读取，沿用平台的间隔和限流规则。遇到登录要求、验证码或限流会停止，页面列出哪些步骤已跳过。定时基础探测不会自动获取评论。

- 评论至少要返回一条有文字的记录。翻页要读到之前没出现过的有效编号。没有下一页、全是重复或缺少前页记录时会说明原因。
- 普通读取和手动验证都会更新本机的最近结果，保留上次成功的时间和版本。升级前的验证单独标记。可以按平台、功能、结果筛选并导出 JSON。
- 自检只保存统计字段。手动验证不写入普通任务历史、内容缓存或解析失败样本。平台仍能看到正常访问，浏览器历史和用户另行开启的录制按各自的设置工作。含有访问参数的分享链接建议直接在控制台粘贴，避免留在命令行历史里。

```bash
sociallens doctor                        # 连接、安装环境和各类验证数量
sociallens checks --platform bilibili    # 查询本机记录，不发起平台请求
sociallens checks --verify "替换为作品链接或 BV 号" --keyword 露营
```

`GET /api/v1/health/actions?platform=bilibili` 和 MCP `action_health` 只读本机记录。`POST /api/v1/health/verify` 接受 `url`、可选的 `keyword` 和 `check_next`。命令行验证中有步骤未通过时返回退出码 1。基础探测仍使用 `/api/v1/health/platforms`。

**版本更新。** 默认启动不会查询更新。控制台的「检查更新」和 `sociallens update` 只读取 GitHub 稳定版信息。停止服务后可选择下面一种操作。

```bash
sociallens desktop --auto-update   # 本次启动时自动检查并安装可用新版
sociallens update --apply          # 安装后留待下次 desktop 启动
sociallens update --rollback       # 切回上一次安装，随后运行 sociallens desktop
```

更新器用 [GitHub 发布信息](https://docs.github.com/en/rest/releases/releases#get-the-latest-release)里的 SHA-256 核对安装包及内置扩展，使用 uv 在 `~/.sociallens/desktop/` 独立安装并试启动。失败时保留原版本。仅影响 `desktop` 启动的服务，原命令行、MCP、源码和数据目录保持原样。切换版本不会回滚数据库。Chrome 的已解压扩展仍需[手动加载或刷新](https://developer.chrome.com/docs/extensions/get-started/tutorial/hello-world#reload)。可选择终端显示的新版 `extension` 目录，也可从安装向导下载配套扩展。

## 创作研究

启动后端后，打开 [创作研究](http://127.0.0.1:17800/ui/#/research)。点“查看示例”就能体验完整流程，示例使用虚构评论，无需扩展或模型密钥。在线读取使用配套的 Chrome 扩展和当前平台的登录状态。

| 入口 | 用法 | 如何看结果 |
|---|---|---|
| [评论分析](http://127.0.0.1:17800/ui/#/research?tab=report) | 粘贴链接、含链接的分享文字或 BV 号，或在帖子详情点“分析评论”。默认读 200 条或 20 页，先到即停。 | 展开主题查看原话、不同意见和回复。账号和原话编号仅在单篇内有效。可导出 Markdown，或把报告、单条原话存入知识库。 |
| [账号追踪](http://127.0.0.1:17800/ui/#/research?tab=tracking) | 粘贴账号主页，或在详情点“追踪作者”。添加时检查一次，默认以后手动检查。 | 只检查作品列表第一页。首批作品用作比较起点，后来首次出现的可能是旧作。对比两次都有的赞、评论、播放、转发及收藏数，缺值跳过。 |
| [选题研究](http://127.0.0.1:17800/ui/#/research?tab=topics) | 输入一个关键词，默认在小红书、抖音、B 站和 YouTube 各取首篇搜索结果，读最多 40 条评论或 2 页。 | 每站可选 1 到 3 篇，每篇最多 200 条或 5 页。列出各篇证据和失败原因，跨作品不合并账号。只描述本次样本。 |
| [知识库](http://127.0.0.1:17800/ui/#/research?tab=library) | 在详情里保存帖子、评论或可用的字幕，也可以保存报告、新建笔记、加标签和批注。 | 按字词、标签、平台或类型检索。支持编辑、导出文本和删除。清理普通缓存会保留收藏。 |

**核对样本。** 本地规则识别明确的中英文提问、困难和反例，可能漏掉隐含意思。可补充最多 8 个关注词。少于 20 条有实质内容且文字不同的主评时，只列线索。生成选题草稿还需要至少两个可区分的提问账号和两种不同的说法。回复、赞数和同一账号的重复留言都不会增加账号数。

**离线复核。** 用 `sociallens digest <作品链接> --hide-authors` 生成 JSON。单篇分析可导入 1 份，选题研究可同时导入 2 到 12 份，需包含平台和不同的作品编号组合。也可用[同一账号多次提问的样本](docs/skills/examples/accounts.json)试跑。

**定期检查。** 可选择每 6、12、24 或 168 小时检查一次，需后端和扩展在线。队列忙或暂停时延后，遇到登录、验证或限流提示会暂停，处理后请手动检查。每个账号保留最近 30 次检查和已见作品的最新数据。移除追踪会删除这些记录及追踪所需的小红书主页访问参数。普通缓存和已收藏内容单独管理。

**保存与分享。** 报告留在当前网页内存，刷新前请导出或保存。报告省去账号昵称，但评论正文、标题、字幕和批注仍可能含个人信息。保存前可编辑预览。知识库保存在本机，连接的 AI 客户端能读取检索结果，请在分享前核对内容。

## 控制台

后端起来后打开 http://127.0.0.1:17800/ 。纯静态页面加原生 ES module，没有构建步骤；深色模式跟随系统（左下角可手动切换），语言跟随浏览器，左下角可切换中英文。地址栏记录当前页面和搜索参数。创作研究的报告需单独保存。

- **搜索**：顶部一条命令栏，选平台、动作、参数，"一页"或"连续到 N 条"；⌘ / Ctrl + 点击平台可同时搜多个平台，结果按平台分组。输入框里直接粘帖子或用户链接也能识别。结果可在表格和卡片之间切换（小红书、抖音这类图片为主的平台默认卡片），评论按楼层展示。快捷键：`/` 聚焦输入框，`j` `k` 上下，`o` 打开详情，`t` 切换表格 / 卡片。
- **详情抽屉**：按内容类型排版（视频、图文轮播、长文、推文卡片），正文里的链接、@用户、#话题 都能点；有评论 tab、作者主页和 TA 的帖子、指标变化、媒体下载和原始 JSON，可展开成全宽详情页。不新开页面就能拿到的平台会自动补全详情，需要新开页面的平台点一下才补全，避免多占配额。
- **数据**：查询记录和本地缓存（帖子、用户、评论），可按平台浏览、导出 JSON / CSV / Excel（用 Excel 看请选 Excel：CSV 里十几位的数字 id 会被 Excel 变成科学计数法、丢掉后几位），历史查询可一键重新打开。「存储」分页显示各类数据占了多少空间，可以按保留策略清理或单独清空某一类。
- **任务**：连续拉取、下载和普通任务放在一起，按进行中 / 已完成 / 失败分组，带进度和取消；在这里新建下载。
- **状态**：风控暂停、探测失败、扩展掉线等告警在最上面，可一键恢复；每个平台一块砖，显示登录状态、页面加载配额和探测结果；下面是风控事件记录。
- **接口**：各平台能力矩阵（悬停平台图标看该平台说明）、从 OpenAPI 生成的 REST 列表（带 curl 示例，GET 可直接试）、MCP 的 tool 列表和接入命令。

![控制台：接口页](docs/assets/console-api.png)

## REST 接口

所有响应都是 `{"success": true, "data": ...}` 或 `{"success": false, "error": {"code", "message"}}`。列表类接口返回 `data.items`、`data.total` 和顶层 `cursor`，把 `cursor` 原样传回去取下一页（cursor 绑定一个会话标签页，十分钟内有效；同一平台再发起一次同类查询会顶掉那个页面，旧 cursor 随之失效）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/status` | 扩展是否在线、各平台登录态、队列与配额 |
| GET | `/api/v1/platforms` | 已注册平台及其能力 |
| GET | `/api/v1/resolve?q=` | 识别一条链接 / id 属于哪个平台、哪个对象；App 分享的短链接会先展开 |
| GET | `/api/v1/{platform}/search?keyword=&type=post\|user&cursor=` | 搜索 |
| GET | `/api/v1/queries?platform=&action=&q=&limit=` | 查询历史。`GET /api/v1/queries/{id}` 按当时的条目 ID 返回当前缓存，`metrics_then` 为查询时或之前最近的快照。`GET /api/v1/items/{kind}/{platform}/{id}/history` 按时间从早到晚返回最多 200 条变化记录 |
| GET | `/api/v1/known-issues?platform=` | 已知问题清单（未解决 / 待验证 / 站点限制 / 有意为之） |
| GET | `/api/v1/risk/events?platform=&limit=` | 风控命中记录（验证码 / 限流）及其之前 10 / 60 分钟的页面加载、任务、调用来源；只记录不干预，用来摸各站真实阈值 |
| GET | `/api/v1/health/platforms` | 各平台探测状态（ok / broken / blocked / skipped、broken_since）；`POST /api/v1/health/check` 立即探测，默认每 6 小时自动跑一次（`SOCIALLENS_HEALTH_INTERVAL_MIN`，0 关闭） |
| GET | `/api/v1/search?keyword=&platforms=a,b,c&type=post\|user` | 多平台同时搜索：各平台并行、各自限速，结果按平台分组，每组自带 cursor 和 error |
| GET | `/api/v1/{platform}/posts/{id}` | 帖子详情 |
| GET | `/api/v1/{platform}/posts/{id}/comments?cursor=` | 评论 |
| GET | `/api/v1/{platform}/posts/{id}/transcript?lang=&cid=` | 视频字幕/口播文稿（YouTube 后端直取免开浏览器，B 站走登录态标签页） |
| GET | `/api/v1/{platform}/posts/{id}/comments/{comment_id}/replies?cursor=` | 评论的回复 |
| GET | `/api/v1/comments/digest?url=` | 同下，直接传帖子链接（含短链接） |
| GET | `/api/v1/{platform}/posts/{id}/comments/digest?limit=200` | 读取最多 `limit` 条记录（1–1000）或 `max_pages` 页（1–100），返回作品、统计、已知赞数的前 20 条及其余文字评论。缺赞为 `null`，计入 `stats.without_likes`。REST 和 MCP 均可传 `include_post=false` 跳过详情，`resolved` 保留平台和作品 ID。 |
| GET | `/api/v1/{platform}/users/{id}` | 用户资料 |
| GET | `/api/v1/{platform}/users/{id}/posts?cursor=` | 用户帖子 |
| GET | `/api/v1/{platform}/feed?cursor=` | 推荐流 / 首页时间线 |
| GET | `/api/v1/{platform}/trending` | 热榜（`kind=posts` 或 `kind=topics`） |
| POST | `/api/v1/{platform}/collect` | 连续拉取：后台自动翻页到 `limit` 条，去重合并（支持 `stop_at_cached` / `since_time` 增量早停） |
| POST | `/api/v1/{platform}/actions/{action}` | 运行平台专属动作（见 `get_capabilities` 的 `extra_actions` 与参数） |
| POST | `/api/v1/{platform}/posts/{id}/download` | 下载帖子的全部媒体到 `data/downloads/` |
| GET | `/api/v1/tasks/{id}` | 任务状态、结果、进度 |
| GET | `/api/v1/tasks?platform=&status=&action=&full=` | 任务列表；结果里默认不带 `items` 和 `raw`（条数在 `result.item_count`），`full=true` 才带 |
| POST | `/api/v1/{platform}/resume` | 清除风控导致的队列暂停 |
| GET | `/api/v1/items?kind=&platform=&q=&author=&since=&until=&min_likes=&order=` | 检索和浏览本地缓存（SQLite FTS5 + 短词兼容 + 过滤排序，`kind=all` 跨类型检索） |
| GET | `/api/v1/storage` | 各类数据的占用和保留策略 |
| POST | `/api/v1/export/xlsx` | `{"rows": [...], "name": "文件名"}` 生成 .xlsx：字符串（含 id）存成文本，数字存成数字 |
| POST | `/api/v1/storage/prune` | 清理旧数据：不带参数按保留策略；`{"older_than_days": {"items": 90}}` 指定目标和天数，0 表示全部 |

```bash
# 连续拉取 300 条搜索结果并等待完成
curl -X POST http://127.0.0.1:17800/api/v1/bilibili/collect -H "content-type: application/json" \
  -d '{"action": "search_posts", "params": {"keyword": "露营"}, "limit": 300, "wait": true}'

# 下载一条视频
curl -X POST http://127.0.0.1:17800/api/v1/douyin/posts/7663480658576264457/download -H "content-type: application/json" -d '{"wait": true}'
```

完整的参数和每个平台的 id 形式见控制台的「接口」页，或 http://127.0.0.1:17800/docs 。

## MCP

插件方式已经配置好工具时，无需再次注册。运行 `sociallens agent check --client codex` 检查安装和浏览器连接，客户端可替换为 `claude` 或 `openclaw`。在 Agent 里实际调用 `status` 和 `list_platforms` 确认当前会话可用。

手动配置时可先启动本机服务，再让 MCP 客户端启动 `sociallens-mcp`。它通过标准输入输出与客户端通信，并请求本机接口。

```bash
# Claude Code
claude mcp add sociallens -- uv run --project /path/to/SocialLens/backend sociallens-mcp
```

用方式一安装时，运行 `claude mcp add sociallens -- sociallens-mcp`。

```json
{
  "mcpServers": {
    "sociallens": {
      "command": "uv",
      "args": ["run", "--project", "/path/to/SocialLens/backend", "sociallens-mcp"],
      "env": { "SOCIALLENS_URL": "http://127.0.0.1:17800" }
    }
  }
}
```

`comment_report`、`research_topics` 可直接分析。`search_library`、`get_library_item` 和 `tracked_accounts` 只读取本机收藏或追踪记录，不触发平台请求。

tools：`status`、`list_platforms`、`get_capabilities`、`run_action`、`search`（platform 传逗号分隔的多个平台即多平台并行搜索）、`search_cache`（本地 SQLite FTS5 缓存检索）、`get_post`、`get_comments`、`get_transcript`（视频字幕/文稿）、`resolve`（识别链接是哪个平台的什么内容，App 分享的短链接会自动展开）、`comment_digest`（传帖子链接或平台 + id，自动翻页拉评论，压缩成统计 + 高赞评论 + 其余评论的摘要，包含评论文字、点赞和时间，默认隐藏昵称）、`get_replies`、`get_user`、`get_user_posts`、`get_feed`、`get_trending`、`collect`、`download`、`health`、`known_issues`、`query_history`、`get_query`、`item_history`、`list_downloads`、`get_task`、`resume`。后端的错误（`not_logged_in`、`captcha_required`、`cursor_expired` 等）带 `hint` 原样作为 tool error 交给模型。

## CLI

`sociallens` 不带参数时照常启动后端；也提供轻薄命令行子命令（默认 JSON 输出，`-f md` 输出 Markdown）：

```bash
sociallens doctor --json                       # 一键体检（后端、扩展告警、SQLite WAL/FTS5、token 权限、ffmpeg/yt-dlp、代理、Skills）
sociallens search bilibili "露营" -f md         # 搜索（支持逗号分隔多平台）
sociallens transcript youtube <video_id>       # 免开浏览器拉取公开字幕
sociallens cache --q "露营" --min-likes 50      # 检索本地 SQLite 缓存
sociallens report <作品链接> --focus "字幕导出"    # 单篇评论报告
sociallens report --digest docs/skills/examples/accounts.json
sociallens topics "旅行剪辑" --platforms bilibili,youtube
sociallens topics "剪辑" --digests a.json b.json  # 对比已有摘要
sociallens tracking --id 1 --checks 3           # 只读最近三次记录
sociallens library --q "导出" --tag "选题"        # 检索个人收藏
sociallens library --id 1                      # 读取一项收藏
sociallens skill list                         # 查看五个任务和提示词，不连接后台
sociallens skill demo sociallens-topics        # 读取虚构选题材料，交给 Agent 分析
sociallens skill status --target codex         # 检查新装目录和旧版通用目录，也可换成 claude 或 openclaw
sociallens skill link                          # 使用通用目录和 Claude 目录，保留已安装的 Codex 位置
sociallens skill link --copy                   # 直接复制。修改过的副本不会被覆盖或自动删除
```

prompts：`analyze_comments`（参数：帖子链接），让模型调 `comment_digest` 后按可用证据写一份评论分析，样本较小时只列具体反馈。在 Claude Code 里是 `/mcp__sociallens__analyze_comments`。

## 下载与代理

文件落在 `data/downloads/{platform}/{作者 id}/{帖子 id}_{序号}.{ext}`。B 站有 ffmpeg 时取 DASH 最高画质并合并音视频；Reddit 视频的音轨单独合并；头条视频只取最高画质；YouTube 和 TikTok 交给 yt-dlp。

后端下载和 yt-dlp 默认沿用系统代理（环境变量 `HTTPS_PROXY`，否则读 Windows / macOS 的系统代理设置），和浏览器走同一条线路。`SOCIALLENS_DOWNLOAD_PROXY=off` 关掉，或直接填一个代理地址。

## 数据保留

后端每 24 小时按保留策略清理一次（`SOCIALLENS_PRUNE_INTERVAL_H`，0 关闭）。默认只清理会无限增长、又不是你要看的东西：

| 数据 | 默认保留 | 环境变量 |
|---|---|---|
| 已结束的任务（每条带完整结果，结果里的条目已另存进缓存） | 30 天 | `SOCIALLENS_RETAIN_TASKS_DAYS` |
| 平台探测记录 | 30 天 | `SOCIALLENS_RETAIN_HEALTH_DAYS` |
| 录制样本 `raw/` | 30 天 | `SOCIALLENS_RETAIN_RAW_DAYS` |
| 下载临时分片 `uploads/` | 1 天 | `SOCIALLENS_RETAIN_UPLOADS_DAYS` |
| 脱敏故障骨架 `traces/` | 14 天 | `SOCIALLENS_RETAIN_TRACES_DAYS` |
| 缓存的帖子 / 用户 / 评论、查询记录、指标快照、风控事件 | 一直保留 | `SOCIALLENS_RETAIN_{ITEMS,QUERIES,SNAPSHOTS,RISK_EVENTS}_DAYS` |

0 表示一直保留。下载的媒体文件永远不会被自动删除。`backend.log` 满 10 MB 轮转，保留 3 个旧文件（`SOCIALLENS_LOG_MAX_MB`、`SOCIALLENS_LOG_BACKUPS`）。

## 安全边界

- 后端永远不接触平台凭证，登录态只在浏览器里；后端只绑定 127.0.0.1。
- 网页不能调用本地接口：Host 头必须是 `127.0.0.1` / `localhost` / `[::1]`（挡住 DNS 重绑定）；`/api/` 下来自浏览器的请求只放行控制台本身和扩展，其他网站发起的请求（带外站 Origin，或 `Sec-Fetch-Site` 为 cross-site / same-site）一律 403。curl、MCP、脚本不带这些头，不受影响。确实要用别的主机名访问后端时，设 `SOCIALLENS_ALLOWED_HOSTS=名字1,名字2`。
- 不做验证码识别、风控绕过、登录自动化。
- 用户平常浏览的数据默认不保存，拦截层只处理 API 任务触发的流量。
- 任务只在扩展自己开的、独立工作窗口里的页面执行；用户自己的标签页不会被用来执行任务，也不会被跳转或关闭。

## 开发

**接入新平台。** 在仓库根目录运行 `uv run --project backend python scripts/platforms.py new sample_board --name 示例论坛 --host board.example.org --dry-run` 预览。去掉 `--dry-run` 后生成后端、扩展、测试、文档和指定网站的权限配置。初始版本只检查页面是否就绪，没有公开读取功能。实现后运行 `uv run --project backend python scripts/platforms.py check` 核对动作和网站权限，需先在 `extension` 安装依赖。详见[接入与验收](docs/platform-setup.md)。

```bash
uv run --project backend --extra dev ruff check --config backend/pyproject.toml backend/sociallens backend/tests backend/hatch_build.py scripts/scrub_fixtures.py scripts/e2e_research.py scripts/e2e_setup.py scripts/platforms.py  # 后端与脚本静态检查
uv run --project backend --extra dev pytest backend/tests -q -rs  # 后端测试，用假扩展走真实 WebSocket 协议
pnpm --dir extension typecheck                 # 扩展类型检查
node --test backend/tests/ui_history.test.mjs backend/tests/ui_research.test.mjs backend/tests/ui_setup.test.mjs   # 控制台历史、导出、评论分析和采样提示
pnpm --dir extension test                      # 扩展单元测试

# 真浏览器端到端（后端在跑、扩展已 build，首次要装 Playwright 的 Chromium）
uv run --project backend --extra dev python -m playwright install chromium
uv run --project backend --extra dev python scripts/e2e_setup.py
uv run --project backend --extra dev python scripts/e2e_research.py  # 隔离临时数据，模拟平台响应，无需登录
uv run --project backend --extra dev python scripts/e2e_chrome.py
```

解析测试读取 `backend/tests/fixtures/{platform}/` 中的模拟数据和已审核样本。缺少样本的测试会跳过。

1. `scripts/sample_*.py` 将原始响应保存在本机的 `backend/tests/fixtures_raw/`。其中可能含账号信息，不能提交。
2. 用 `uv run --project backend python scripts/scrub_fixtures.py --structure-only all` 查看各平台的数据结构。只保留类型和允许的字段名，未知字段会改名。结构文件无法替代解析测试。
3. 有脱敏规则的平台可执行 `uv run --project backend python scripts/scrub_fixtures.py {platform}`。输出先保存到不入库的 `backend/tests/fixtures_review/`。发现已知的敏感字段、原始账号标识或昵称残留时脚本会停止。自动检查无法涵盖所有内容，逐个核对正文、链接、头像和账号信息后再把需要的文件复制到 `fixtures/`。提交前运行 `uv run --project backend pytest backend/tests/test_fixture_hygiene.py`。

新增一个平台：复制 `docs/platforms/_template.md` 填能力清单；在扩展的 `platforms/{platform}/`（URL 匹配、登录检测）和 `page/platforms/{platform}.ts`（页面动作，返回原始 JSON）写扩展侧；在后端 `platforms/{platform}/` 写 adapter（能力、限速、入口 URL）和 parser（纯函数，转统一模型）；在 `manifest.json` 加 host 权限。开发时可用的通用页面动作：`echo`、`fetch`、`wait_capture`、`scroll_capture`、`dom_probe`、`list_captures`、`find_scripts`、`read_element`、`click`、`type`。

改了后端要重启 `uv run sociallens`；改了扩展要重新 `pnpm build` 并在 `chrome://extensions` 里刷新。

## Docker（仅后端）

```bash
docker build -t sociallens-backend backend
docker run --rm -p 127.0.0.1:17800:17800 -v "$PWD/data:/data" sociallens-backend
```

浏览器和扩展在宿主机上；只要端口发布在 127.0.0.1 上，扩展会自动连上容器里的后端。镜像里带 ffmpeg 和 yt-dlp；容器读不到宿主机的系统代理，需要的话用 `-e HTTPS_PROXY=http://host.docker.internal:7897` 传进去。

## 目录

```
backend/   FastAPI 后端：api/ ws/ tasks/ collect/ download/ platforms/ mcp/ models/ storage/ ui/
extension/ MV3 扩展：background/（WS 客户端、标签页路由）content/（桥接）page/（拦截与页面动作）platforms/ popup/ work/
skills/    可安装的 Agent Skills
docs/      各平台接口笔记、Skill 使用示例、README 用图
scripts/   端到端测试与录样本脚本
data/      运行时生成：token、SQLite、录制样本、下载、日志（不入库）
```

## 许可证

本项目按 [PolyForm Noncommercial 1.0.0](LICENSE) 发布：个人学习、研究、业余项目，以及学校、公益和研究机构可以免费使用、修改和分发，但不得用于任何商业目的。需要商业授权请联系作者。

欢迎贡献；提交前请读 [CONTRIBUTING.md](CONTRIBUTING.md) 里的贡献授权条款。

## 免责声明

**用途限制。** 本项目只用于个人学习、技术研究和管理你自己的账号数据，不得用于商业采集、数据转售或任何营利活动。如果你下载后不打算在这些范围内使用，请在 24 小时内删除。

**守法使用。** 你需要遵守所在地区的法律法规，以及各平台的用户协议。用本项目做了违法违规的事，后果由你自己承担，与本项目及作者无关。

**风险自负。** 本项目可能有未知的缺陷。自动化访问也可能被平台判定为异常，导致验证码、限流、账号受限甚至封禁；本项目虽然刻意压低了请求频率，但不能保证不会发生。设备、账号、数据方面的一切风险和损失都由使用者自行承担。

**不作保证。** 本项目按"现状"提供。作者不保证它的准确性、完整性、时效性或可用性，平台接口随时可能变化并导致功能失效。因使用本项目产生的任何直接或间接损失，作者概不负责。

**与平台无关。** 本项目和文中提到的任何平台都没有关联，未获得其授权或背书。平台名称和图标归各自所有者所有，出现在这里只是为了标识。

**知识产权。** 本项目的代码和文档受著作权法及相关国际条约保护，权利归开发者所有。你可以在 [LICENSE](LICENSE) 允许的范围内，并在遵守本声明和相关法律的前提下下载、使用和修改它。

**接受条款。** 使用本项目的代码或功能，即表示你已经读过并接受以上全部内容，并自愿承担相应的风险和后果。若不同意，请不要使用。开发者保留随时修改本声明的权利，并对本声明拥有最终解释权。
