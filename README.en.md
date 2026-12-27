<div align="center">

<img src="docs/assets/logos/bilibili.png" width="28" alt=""> <img src="docs/assets/logos/xiaohongshu.png" width="28" alt=""> <img src="docs/assets/logos/douyin.png" width="28" alt=""> <img src="docs/assets/logos/kuaishou.png" width="28" alt=""> <img src="docs/assets/logos/weixin_mp.png" width="28" alt=""> <img src="docs/assets/logos/youtube.png" width="28" alt=""> <img src="docs/assets/logos/x.png" width="28" alt=""> <img src="docs/assets/logos/reddit.png" width="28" alt=""> <img src="docs/assets/logos/zhihu.png" width="28" alt=""> <img src="docs/assets/logos/tiktok.png" width="28" alt=""> <img src="docs/assets/logos/instagram.png" width="28" alt=""> <img src="docs/assets/logos/linkedin.png" width="28" alt=""> <img src="docs/assets/logos/toutiao.png" width="28" alt="">

# SocialLens

**Let your AI see the social media you can see.**

[中文](README.md) | English

![platforms](https://img.shields.io/badge/platforms-14-0f766e) ![python](https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white) ![fastapi](https://img.shields.io/badge/FastAPI-REST-009688?logo=fastapi&logoColor=white) ![chrome](https://img.shields.io/badge/Chrome-MV3%20extension-4285f4?logo=googlechrome&logoColor=white) ![mcp](https://img.shields.io/badge/MCP-server-8a5cf6) ![local](https://img.shields.io/badge/binds-127.0.0.1%20only-555) ![license](https://img.shields.io/badge/license-PolyForm%20Noncommercial-b45309)

</div>

Ask Claude, Cursor or any MCP client to "analyse the comments under this video", and it goes to YouTube, X, Reddit, TikTok, Instagram, Bilibili, Xiaohongshu and 7 more platforms itself: searching, reading comments, opening profiles, through the accounts you are already signed in to in your browser. You can also click around in the local web console, or call it as a REST API from your own scripts. No platform API keys, and your credentials never leave the browser.

**First use** · [Load the extension](#quick-start), copy the setup prompt and paste it into a local Agent. [Setup guide](INSTALL_AGENT.md) · [Privacy and permissions](docs/extension-privacy.md)

![Console: search page with the detail drawer](docs/assets/console-query.en.png)

> For personal use only: your own accounts, the content you can already see. The project does no captcha solving, no risk-control evasion and no login automation. When a site shows a captcha, the task fails and the queue pauses until you handle it yourself.

## Try a task

Follow [Quick start](#quick-start), then click the extension, pick a task and choose **Demo → Copy demo prompt**. Paste it into your Agent. All five synthetic examples ship with the package. You can try them without signing in to a site, saving anything or tracking an account. Switch to **My task** to use your own material.

| Question | Skill | For your own task |
| --- | --- | --- |
| What do viewers keep asking about? | [comment-insights](skills/comment-insights/SKILL.md) | Give a post link, BV ID or saved comment digest. |
| Which question should I cover first? | [sociallens-topics](skills/sociallens-topics/SKILL.md) | Agree on a keyword and sites, then compare sample quotes and counterexamples per post. |
| What changed on this account? | [sociallens-tracking](skills/sociallens-tracking/SKILL.md) | Check local observations and distinguish newly seen posts from publication dates. |
| Do my saved sources support this claim? | [sociallens-library](skills/sociallens-library/SKILL.md) | Check saved material only. Separate original text, annotations and reports derived from the same post. |
| How do I turn one source into two drafts? | [platform-drafts](skills/platform-drafts/SKILL.md) | Provide material and platforms. Preview drafts and claims to verify, without publishing. |

You can also ask your Agent to demonstrate a SocialLens task using the bundled examples. `get_skill_example(language="en")` lists all five skills. `get_skill_example(skill="sociallens-tracking", language="en")` returns the practice task and synthetic data. In the default on-demand mode this works even with the server stopped. The examples include Chinese source material.

## Analyse a comment section in one line

After [installation](#quick-start), paste a link in [Research](#creator-research) to review requests, counterpoints and draft ideas. You can also ask Claude directly.

```
What is the audience talking about under this video? https://youtu.be/VIDEO_ID
```

Use a post URL, a share link (youtu.be, b23.tv, xhslink.com, v.douyin.com) or a Bilibili BV ID. By default, `comment_digest` stops at 200 records including replies or 20 pages, whichever comes first. For a larger sample, try `limit=500, max_pages=40`. The MCP digest hides display names by default. Set `hide_authors=false` to include them. Text and URLs may still identify people. Preview locally with `sociallens digest <link> --hide-authors` before sharing. For HTTP calls, use `hide_authors=true` to hide names.

`pagination_exhausted=true` means the platform returned no next page. Check `count_comparison` against the reported totals. `complete=true` requires the end of pagination, matching known totals and no filtered records. Even matching counts cannot prove that every reply was visible.

The [comment-insights skill](skills/comment-insights/SKILL.md) checks whether a popular comment reflects a recurring request. It cites short quotes by position in the digest. Try this [synthetic sample](docs/skills/examples/tutorial.json) from the repository root without connecting to a social platform.

```text
$comment-insights Read docs/skills/examples/tutorial.json. What do viewers keep asking for? What should I cover next?
$comment-insights Read the post list and digests in docs/skills/examples/series/. Which videos have questions about exporting subtitles? Do they all mention Mac and SRT?
```

Codex can discover the skill in this checkout. For Claude Code, copy `skills/comment-insights` into your project's `.claude/skills/` directory and use `/comment-insights`. For live posts, [connect the MCP server](#mcp). The existing Claude Code prompt `/mcp__sociallens__analyze_comments LINK` also works independently for one post.

**Does the same request come up in other videos?** Supply several links or ask the skill to find related posts by the same creator. By default, it chooses up to three posts including the starting post, using the first page of the creator's work. It counts each post once and cites quotes, sample sizes and collection limits for each. Account references are local to each digest, so they cannot give a unique audience count across posts.

**Has the creator covered this since?** Before suggesting a new topic, the skill checks the available post list and compares individual comment times with later releases. In the [follow-up example](docs/skills/examples/follow-up/), the creator has posted a guide to stock footage sites. A viewer still needs the exact clips used in the lesson.

**What if there are very few comments?** A single concrete bug report can justify investigation. With fewer than 20 top-level comments containing text, or when one account, conversation or template dominates, the skill and prompt stick to concrete observations and skip sentiment percentages and topic rankings. Try the [thread example](docs/skills/examples/small-thread.json). The cutoff is a conservative reporting choice. A passing greeting does not strengthen the case for a topic.

**Do five requests outweigh three?** In the [account example](docs/skills/examples/accounts.json), one account asks for color-grading tips five times. Three accounts with the same display name ask about exporting subtitles. The skill uses `author_ref` to distinguish accounts within a single digest. When the field is missing, it counts comments only. The report cites short quotes with likes and references, omits display names by default and limits conclusions to this sample.

Beyond comments, the same tools let an AI search one topic across platforms, check what an account posted lately, follow how a few posts' numbers move, and export results to Excel for you.

## Turn one source into two drafts

Use [platform-drafts](skills/platform-drafts/SKILL.md) with your own text or a comment analysis. Its [14-platform guide](docs/skills/platform-research.md) separates published rules and recommendation signals from editorial ideas to test. Try the [sample brief](docs/skills/examples/platform-drafts/source.md) to see how the same evidence can become a Xiaohongshu carousel and a Bilibili video script.

You can ask for drafts from a post link, BV ID or saved digest in one request. All versions reuse the same comment sample. The [photography example](docs/skills/examples/chair-study/) includes complete Xiaohongshu and Douyin video scripts.

```text
$platform-drafts Read docs/skills/examples/platform-drafts/source.md. Draft a Xiaohongshu carousel and a Bilibili script. Explain why this sample stopped at 80 records.
$platform-drafts Use only docs/skills/examples/chair-study/comments.json. Pick a question for Xiaohongshu and Douyin videos. I plan to photograph an old chair with my phone from the same angle in side and front light. I have no results yet.
```

To keep your own voice, supply past drafts or ask the skill to check an account you identify. The [account example](docs/skills/platform-drafts.md#按自己的账号写) separates recurring writing choices from viewer questions and performance. If you supply only titles, the script is new copy.

Ask for a peer study to see how similar posts approach the topic. The skill uses search to discover examples, then compares recent work by the same creator. Try the [offline samples](docs/skills/examples/peer-study/) or [connect MCP](#mcp) for live reads.

After publishing, share what went live and anonymized counts to [review the change](docs/skills/platform-drafts.md#发布后复盘). Public counters alone cannot establish impressions or retention.

For Claude Code, copy the entire `skills/platform-drafts` folder to `.claude/skills/` and use `/platform-drafts`. The local checker tests your length, tag and wording constraints. The drafts stay in the conversation unless you ask for local files. This skill cannot upload media, save to platform draft folders or publish.

## What it is for

**Good for** quick lookups and small-scale research:

- Search a keyword, read a post's comments, look at an account's profile and posts, from the console or by asking an AI such as Claude over MCP.
- Compare one topic across several platforms side by side.
- Track a few posts or accounts. SocialLens saves the first nonempty set of metrics and subsequent changes it observes.
- Gather material for topic research, competitor analysis or content planning, in the hundreds to a few thousand items.
- Keep copies of videos and images you can already see.

**Not for**:

- Bulk collection of tens or hundreds of thousands of items, or long unattended runs. It uses your one browser and one set of accounts, spaces requests 2–6 s apart per platform, opens at most 8–40 new pages per platform every 10 minutes, and stops for you when a captcha appears.
- Servers or headless machines: the extension needs a Chrome with a window.
- Rotating accounts, proxy pools, or reaching content your own account cannot see.
- Commercial use (see [License](#license)).

## How it works

A Chrome extension intercepts and executes each site's own requests inside your signed-in tabs and hands the data to a local FastAPI backend. The backend serves a unified REST API, an MCP server and a web console on `127.0.0.1:17800`, and never touches your credentials.

![Architecture](docs/assets/architecture.en.png)

- **The extension stays thin.** It only intercepts and executes. Parsing, normalisation, storage and the public API all live in the backend.
- **Two strategies.** `call` runs the site's API inside the tab (Bilibili, Reddit and other sites whose requests are unsigned or reproducible). `navigate` opens a page and only captures what the site requests by itself (Xiaohongshu, Douyin, Instagram and other sites with non-reproducible signatures); paging scrolls or clicks in the same tab.
- **One data model.** Everything becomes `SocialPost`, `SocialUser`, `SocialComment`, `MediaItem`. Fields a platform lacks are null; the platform's own fields stay in `raw`.
- **Per-platform rate limits.** One queue per platform with a jittered interval plus a "no more than N fresh page loads per 10 minutes" budget. Over budget, tasks wait in the queue instead of failing.
- **Your tabs are left alone.** Pages the extension opens live in a separate work window, at most three per platform, reclaimed after five idle minutes. Every task runs in that window only: your own tabs, even open ones on the same platform, are never used to send requests, never navigated, scrolled or closed, so a captcha a task provokes does not land on the page you are reading. The work window stays open once created (a small note page keeps it alive), so later tasks only add tabs and never pop it up again; shrink it or move it to another screen, the position is remembered. Don't minimize it or cover it completely: some platforms page only while the page is visible.

## What each platform supports

| Platform | Search posts | Search users | Post | Comments | Replies | Profile | User posts | Feed | Trending | Download |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| <img src="docs/assets/logos/bilibili.png" width="16" alt=""> Bilibili | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ | ✓ |
| <img src="docs/assets/logos/xiaohongshu.png" width="16" alt=""> Xiaohongshu | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/douyin.png" width="16" alt=""> Douyin | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/kuaishou.png" width="16" alt=""> Kuaishou | ✓ | ✓ | ✓ | ✓ | – | ✓ | ✓ | ✓ | – | ✓ |
| <img src="docs/assets/logos/weixin_mp.png" width="16" alt=""> WeChat Official Accounts | – | ✓ | ✓ | – | – | ✓ | unverified | – | – | ✓ |
| <img src="docs/assets/logos/weixin_channels.png" width="16" alt=""> WeChat Channels | – | – | – | – | – | – | – | – | – | – |
| <img src="docs/assets/logos/youtube.png" width="16" alt=""> YouTube | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/x.png" width="16" alt=""> X | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/reddit.png" width="16" alt=""> Reddit | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/zhihu.png" width="16" alt=""> Zhihu | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/tiktok.png" width="16" alt=""> TikTok | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/instagram.png" width="16" alt=""> Instagram | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| <img src="docs/assets/logos/linkedin.png" width="16" alt=""> LinkedIn | – | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | unverified |
| <img src="docs/assets/logos/toutiao.png" width="16" alt=""> Toutiao | ✓ | – | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

A tick marks an implemented capability. See [Action checks](http://127.0.0.1:17800/ui/#/setup?tab=checks) for evidence on this machine. Offline samples cover search, details, comments and pagination for Bilibili, Xiaohongshu, Douyin and YouTube, including synthetic examples. Other tests requiring a missing recording are skipped. Endpoint mappings, paging mechanics and known pitfalls for every platform are in [docs/platforms/](docs/platforms/).

Platform notes:

- **WeChat Channels** only has a creator backstage and share-link players on the web, no public entry points, so only a skeleton is registered.
- **WeChat Official Accounts** search and article lists go through the Official Accounts backstage, which requires signing in to your own account at mp.weixin.qq.com (a personal subscription account is enough). The article-list endpoint is easily frozen by the backstage.
- **LinkedIn**'s new web app is server-driven UI. Feed, post detail, profile and people search call the classic voyager API inside the tab; member posts, comments and replies are captured from the classic pages that still exist. Content search and trending have no usable endpoint.
- **YouTube, Reddit, TikTok and Toutiao** work signed out for public content.
- **YouTube and TikTok** downloads go through yt-dlp (optional dependency); the backend downloads everything else directly.

## Quick start

### Start with the browser extension and your local Agent

Use an Agent that can run commands on the computer hosting your browser, such as Codex, Claude Code or OpenClaw. First install needs internet access for dependencies.

1. Extract `sociallens-local-v0.5.1.zip` and keep the folder. Check [Releases](https://github.com/parkour-Cat/SocialLens/releases) for the matching version. If it has not been published, use a trusted local build or the source instructions below.
2. Open `chrome://extensions`, enable Developer mode, click **Load unpacked** and choose the extracted `extension` folder. This preview uses manual loading.
3. Click SocialLens, preview or copy the setup prompt and paste it into your local Agent. Leave the browser open. Provide the extracted folder if the Agent needs it. Handle website sign-in and verification yourself.
4. Once connected, [try a task](#try-a-task) or open the workspace. Reconnect or start a fresh chat if the tool list is stale. Choose **Connect an Agent** to configure another client.

Tools that need the local service start it on demand. The popup also offers restart, update and repair prompts. After an upgrade, repeat `agent setup` for your client to add missing skills and refresh unmodified copies. Local edits are preserved. See the [Agent guide](INSTALL_AGENT.md) and [privacy and permissions](docs/extension-privacy.md).

### Option 1: no build (just uv and Chrome)

1. Install [uv](https://docs.astral.sh/uv/). Download the backend wheel and extension zip from the **same** [release](https://github.com/parkour-Cat/SocialLens/releases). Run these commands in your download directory, replacing the example wheel name with the one you downloaded.

   ```bash
   uv tool install --python 3.12 ./sociallens-0.5.1-py3-none-any.whl
   sociallens desktop
   ```

   Add `--with yt-dlp --with curl-cffi` to the install command for YouTube / TikTok downloads. Data lives in `~/.sociallens/`.
2. Unzip the matching extension. Starting with 0.1.1, the release wheel also serves a matching download from the Status page when the extension is offline or incompatible.
3. Enable developer mode in `chrome://extensions`, choose “Load unpacked” and select the extracted folder. After an upgrade, reload the extension and check Status for version or capability warnings. If running from the main branch, build both components from the same checkout using option 2.

### Option 2: from source

You need Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+ + pnpm, and Chrome. Downloads also want ffmpeg on the PATH.

```bash
# 1. backend
cd backend
uv sync --extra dev            # add --extra download for yt-dlp (YouTube / TikTok downloads)
uv run sociallens              # listens on 127.0.0.1:17800

# 2. extension
cd ../extension
pnpm install
pnpm build                     # output in extension/dist; pnpm watch while developing
```

3. Open `chrome://extensions`, enable developer mode, "Load unpacked" and pick `extension/dist`.
4. The extension connects to the backend by itself. A green dot in the extension popup means it worked; nothing to configure.
5. Open http://127.0.0.1:17800/ for the console, or call the API directly:

```bash
curl http://127.0.0.1:17800/api/v1/status
curl "http://127.0.0.1:17800/api/v1/bilibili/search?keyword=camping"
```

Sign in to a platform in Chrome before querying it. `GET /api/v1/status` lists every platform's login state and login url; platforms you are not signed in to show a "Sign in" link in the popup.

The backend recognises the extension by the fixed extension id from the `key` field in `extension/manifest.json` (through the WebSocket Origin header, which page scripts cannot forge), hence zero configuration. If you change the manifest and the id changes, set `SOCIALLENS_EXTRA_EXTENSION_IDS=<new id>` or paste the content of `data/token` into the popup's advanced settings.

## Setup and action checks

After plugin setup, click the extension to see connection and sign-in details. Use `sociallens agent check --client codex` with your client name and call `status` and `list_platforms` in that Agent. To stop an idle service started by the Agent, use `sociallens agent stop`.

`sociallens desktop` starts or reuses the local service and opens [Installation](http://127.0.0.1:17800/ui/#/setup) in the default browser. From a checkout run `uv run --project backend sociallens desktop` at the repository root. Use `sociallens serve` to start only the server.

**Check a post.** In [Action checks](http://127.0.0.1:17800/ui/#/setup?tab=checks), paste a post with several pages of comments. Optionally enter a search keyword. Each run makes up to four reads with the usual queue limits. Sign-in requirements, captchas and rate limits stop the run. Skipped steps show the reason. Scheduled probes do not fetch comments.

- A comment check needs readable text. A later page must contain a previously unseen readable record ID. Missing continuation, duplicate results and missing earlier pages are reported separately.
- Both ordinary reads and manual checks update the latest status and preserve the time and version of the last success. Older results are labelled. Filter by site, action or result and export the selection as JSON.
- The check log stores counts, times, versions and status codes. Manual checks omit task history, content caches and parser traces. Visits are still visible to the site, browser history and any separately enabled recording. Paste sensitive links in the console to keep them out of shell history.

```bash
sociallens doctor                       # connectivity, installation and check counts
sociallens checks --platform bilibili   # local results only
sociallens checks --verify "replace with post URL or BV id" --keyword camping
```

`GET /api/v1/health/actions?platform=bilibili` and the MCP tool `action_health` read local results. `POST /api/v1/health/verify` takes `url`, optional `keyword` and `check_next`. CLI verification exits with code 1 if any step did not pass. Basic probes remain under `/api/v1/health/platforms`.

**Updates.** Launches skip update checks by default. The console button and `sociallens update` only read the latest stable GitHub release metadata. Stop the server first, then choose one of these commands.

```bash
sociallens desktop --auto-update   # check and install on this launch
sociallens update --apply          # install for the next desktop launch
sociallens update --rollback       # switch back, then run sociallens desktop
```

The updater checks the wheel and bundled extension against the SHA-256 values in [GitHub release metadata](https://docs.github.com/en/rest/releases/releases#get-the-latest-release). It uses uv to install and test the new release in `~/.sociallens/desktop/`. Failures leave the previous version active. Only the desktop server switches versions. The CLI, MCP installation, checkout and data directory stay in place. Switching versions does not restore the database. [Load or reload the unpacked extension in Chrome](https://developer.chrome.com/docs/extensions/get-started/tutorial/hello-world#reload) using the printed `extension` folder or the matching ZIP in Installation.

## Creator research

Start the backend and open [Research](http://127.0.0.1:17800/ui/#/research). **Try example** uses fictional comments and works without an extension or model key. Live reads use the matching Chrome extension and your existing platform sessions.

| Tab | How to use it | Reading the result |
|---|---|---|
| [Reports](http://127.0.0.1:17800/ui/#/research?tab=report) | Paste a post link, share text or BV ID, or select **Analyze comments** from a post. The default cap is 200 records or 20 pages, whichever comes first. | Expand a theme to inspect requests, counterpoints and replies. Account and quote references are local to one post. Export Markdown or save the report or an individual quote. |
| [Tracking](http://127.0.0.1:17800/ui/#/research?tab=tracking) | Paste a profile link or select **Track author**. The console checks once at creation. Later checks are manual by default. | The first page of posts provides a baseline. Newly seen posts may be older. Compare likes, comments, views, shares and saves only when both reads include them. |
| [Topics](http://127.0.0.1:17800/ui/#/research?tab=topics) | Search one keyword on Xiaohongshu, Douyin, Bilibili and YouTube. Defaults to the first post per site, with up to 40 comments or 2 pages. | Choose 1–3 posts per site and up to 200 comments or 5 pages per post. Review evidence and errors separately. Account counts remain local to each post. |
| [Library](http://127.0.0.1:17800/ui/#/research?tab=library) | Save posts, comments, available transcripts and reports. Add notes and tags. | Search by text, tag, platform or type. Edit, export text or remove an item. Ordinary cache cleanup preserves saves. |

**Check the evidence.** Local rules identify explicit requests, difficulties and counterpoints in Chinese and English. Implicit meanings may be missed. Add up to 8 focus terms. Fewer than 20 distinct substantive top-level comments yield leads only. Draft ideas require requests from at least two identifiable accounts in two different wordings. Replies, likes and repeated messages never increase the account count.

**Review offline.** Save JSON from `sociallens digest <post-link> --hide-authors`. Import one digest for a report or 2–12 different platform and post ID pairs for comparison. Try the [repeat requests example](docs/skills/examples/accounts.json).

**Scheduled checks.** Optionally check every 6, 12, 24 or 168 hours while the backend and extension are online. Busy or paused queues defer checks. After a sign-in, verification or rate limit prompt, resolve it and check manually. Tracking retains the last 30 checks and the latest data for each observed post. Removing tracking deletes those records and the profile access parameter used for Xiaohongshu. The ordinary cache and saved library items are managed separately.

**Saving and sharing.** Export or save reports before reloading the page. Display names are omitted, though titles, comments, transcripts and notes may contain personal information. Edit the preview before saving. Connected AI clients can retrieve content from the local library. Review the text before sharing.

## Console

Open http://127.0.0.1:17800/ once the backend runs. Static files and native ES modules, no build step. Dark mode follows the system (switchable at the bottom left), the language follows the browser and can be switched at the bottom left too. The address bar keeps the page and search parameters. Save research reports separately.

- **Search**: one command bar for platform, action and parameters, in "one page" or "up to N items" mode; cmd / ctrl + click a platform to search several at once, with results grouped per platform. Pasted post or user links are resolved. Results switch between a table and cards (image-first sites such as Xiaohongshu and Douyin default to cards); comments render as threads. Keys: `/` focus the input, `j` `k` move, `o` open, `t` table / cards.
- **Detail drawer**: laid out per content type (video, image carousel, long article, tweet card); links, @mentions and #topics in the text are clickable. Tabs for comments, the author's profile and posts, metric history, media downloads and raw JSON; expands to a full page. Platforms that can fetch the full detail without opening a page do so automatically; the ones that need a page load wait for a click, to save the page-load budget.
- **Data**: query history and the local cache (posts, users, comments), browsable by platform and exportable as JSON / CSV / Excel (pick Excel for Excel: it turns long numeric ids in a CSV into scientific notation and drops their last digits); any past query reopens in one click. The Storage tab shows how much space each kind of data takes, and prunes by the policy or clears one kind on demand.
- **Tasks**: collects, downloads and other tasks in one list, grouped as running / finished / failed, with progress and cancel; new downloads start here.
- **Status**: alerts first (paused queues with one-click resume, failing probes, extension offline), then one tile per platform with login state, page-load budget and probe result, then the risk-control log.
- **API**: the capability matrix (hover a platform icon for its notes), the REST list generated from OpenAPI with curl examples (GET endpoints can be tried in place), and the MCP tool list with the connect command.

![Console: API page](docs/assets/console-api.en.png)

## REST API

Every response is `{"success": true, "data": ...}` or `{"success": false, "error": {"code", "message"}}`. List endpoints return `data.items`, `data.total` and a top-level `cursor`; send the cursor back as is for the next page (a cursor is bound to a session tab and stays valid for ten minutes; a new query of the same kind on that platform takes over the tab and voids the old cursor).

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/status` | extension online?, per-platform login state, queues and budgets |
| GET | `/api/v1/platforms` | registered platforms and their capabilities |
| GET | `/api/v1/resolve?q=` | which platform and object a link / id points to; share short links are expanded first |
| GET | `/api/v1/{platform}/search?keyword=&type=post\|user&cursor=` | search |
| GET | `/api/v1/queries?platform=&action=&q=&limit=` | Query history. `GET /api/v1/queries/{id}` returns the current cached items for those IDs with `metrics_then`, the last snapshot at or before the query. `GET /api/v1/items/{kind}/{platform}/{id}/history` returns up to 200 snapshots, oldest first. |
| GET | `/api/v1/known-issues?platform=` | known issues (open / unverified / site limit / by design) |
| GET | `/api/v1/risk/events?platform=&limit=` | risk-control hits (captcha / rate limit) with the page loads, tasks and callers of the previous 10 / 60 minutes; recorded only, to learn each site's real thresholds |
| GET | `/api/v1/health/platforms` | per-platform probe state (ok / broken / blocked / skipped, broken_since); `POST /api/v1/health/check` probes now; runs every 6 h by default (`SOCIALLENS_HEALTH_INTERVAL_MIN`, 0 disables) |
| GET | `/api/v1/search?keyword=&platforms=a,b,c&type=post\|user` | search several platforms at once: parallel, each under its own rate limit, results grouped per platform with their own cursor and error |
| GET | `/api/v1/{platform}/posts/{id}` | post detail |
| GET | `/api/v1/{platform}/posts/{id}/comments?cursor=` | comments |
| GET | `/api/v1/{platform}/posts/{id}/transcript?lang=&cid=` | video subtitles / transcript (YouTube fetches directly on the backend; Bilibili uses logged-in tab) |
| GET | `/api/v1/{platform}/posts/{id}/comments/{comment_id}/replies?cursor=` | replies under one comment |
| GET | `/api/v1/comments/digest?url=` | the same, from a post link (share short links included) |
| GET | `/api/v1/{platform}/posts/{id}/comments/digest?limit=200` | Returns the post, stats, up to 20 text comments ranked by known likes and all remaining text, up to `limit` records (1–1000) or `max_pages` pages (1–100). Missing likes are `null` and counted in `stats.without_likes`. REST and MCP accept `include_post=false` to skip fetching post details. The platform and post ID remain in `resolved`. |
| GET | `/api/v1/{platform}/users/{id}` | profile |
| GET | `/api/v1/{platform}/users/{id}/posts?cursor=` | a user's posts |
| GET | `/api/v1/{platform}/feed?cursor=` | recommendation feed / home timeline |
| GET | `/api/v1/{platform}/trending` | trending (`kind=posts` or `kind=topics`) |
| POST | `/api/v1/{platform}/collect` | collect: page in the background up to `limit` items, deduplicated (`stop_at_cached` / `since_time` incremental stop) |
| POST | `/api/v1/{platform}/actions/{action}` | Run a platform-specific action (see `extra_actions` and params in `get_capabilities`) |
| POST | `/api/v1/{platform}/posts/{id}/download` | download a post's media into `data/downloads/` |
| GET | `/api/v1/tasks/{id}` | task state, result, progress |
| GET | `/api/v1/tasks?platform=&status=&action=&full=` | task list; results leave out `items` and `raw` by default (their count is in `result.item_count`), `full=true` keeps them |
| POST | `/api/v1/{platform}/resume` | clear a pause caused by risk control |
| GET | `/api/v1/items?kind=&platform=&q=&author=&since=&until=&min_likes=&order=` | search and browse the local cache (SQLite FTS5 + short-word fallback + filters; `kind=all` searches across types) |
| GET | `/api/v1/storage` | disk usage per kind of data, and the retention policy |
| POST | `/api/v1/export/xlsx` | `{"rows": [...], "name": "file name"}` to an .xlsx: strings (ids included) stay text, numbers stay numbers |
| POST | `/api/v1/storage/prune` | prune old data: no body applies the retention policy; `{"older_than_days": {"items": 90}}` picks targets and days, 0 means everything |

```bash
# collect 300 search results and wait for completion
curl -X POST http://127.0.0.1:17800/api/v1/bilibili/collect -H "content-type: application/json" \
  -d '{"action": "search_posts", "params": {"keyword": "camping"}, "limit": 300, "wait": true}'

# download one video
curl -X POST http://127.0.0.1:17800/api/v1/douyin/posts/7663480658576264457/download -H "content-type: application/json" -d '{"wait": true}'
```

Full parameters and each platform's id formats are on the console's API page and at http://127.0.0.1:17800/docs .

## MCP

Skip registration if the Agent setup already configured the tools. Verify installation and browser status with `sociallens agent check --client codex` (or `claude`, `openclaw`). Call `status` and `list_platforms` in your Agent to test that session.

For manual registration, start the backend and have your MCP client launch `sociallens-mcp`. It uses stdio with the client and HTTP with the local backend.

```bash
# Claude Code
claude mcp add sociallens -- uv run --project /path/to/SocialLens/backend sociallens-mcp
```

For option 1, run `claude mcp add sociallens -- sociallens-mcp`.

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

Use `comment_report` and `research_topics` for analysis. `search_library`, `get_library_item` and `tracked_accounts` read local records without contacting a platform.

Tools: `status`, `list_platforms`, `get_capabilities`, `run_action`, `search` (pass comma-separated platform ids to search several at once), `search_cache` (local SQLite FTS5 cache search), `get_post`, `get_comments`, `get_transcript` (video subtitles / transcript), `resolve` (what a link points at; share short links are expanded), `comment_digest` (takes a post link or platform + id, pages through a post's comments and compacts them into stats, top comments and the remaining comments, including text, likes and timestamps, with display names hidden by default), `get_replies`, `get_user`, `get_user_posts`, `get_feed`, `get_trending`, `collect`, `download`, `list_downloads`, `get_task`, `resume`, `health`, `known_issues`, `query_history`, `get_query`, `item_history`. Backend errors (`not_logged_in`, `captcha_required`, `cursor_expired`, …) are passed through as tool errors with `hint`.

## CLI

`sociallens` with no arguments starts the backend as before; subcommands provide a thin CLI (JSON by default, `-f md` for Markdown):

```bash
sociallens doctor --json                       # check backend, extension warnings, SQLite WAL/FTS5, token perms, ffmpeg/yt-dlp, proxy, skills
sociallens search bilibili "camping" -f md     # search (supports comma-separated platforms)
sociallens transcript youtube <video_id>       # fetch public subtitles without Chrome
sociallens cache --q "camping" --min-likes 50  # search local SQLite cache
sociallens report <post-link> --focus "captions"
sociallens report --digest docs/skills/examples/accounts.json
sociallens topics "travel editing" --platforms bilibili,youtube
sociallens topics "editing" --digests a.json b.json
sociallens tracking --id 1 --checks 3           # last three checks, local only
sociallens library --q "export" --tag "ideas"   # search saves
sociallens library --id 1                      # read one item
sociallens skill list --lang en                # list skills and prompts offline
sociallens skill demo sociallens-topics --lang en  # synthetic practice material for your Agent
sociallens skill status --target codex         # check Codex and legacy skills. Also accepts claude or openclaw
sociallens skill link                          # use shared and Claude folders and reuse existing Codex locations
sociallens skill link --copy                   # copy explicitly. Local edits block replacement and removal
```

Prompts: `analyze_comments` (argument: the post's link) has the model call `comment_digest` and analyse comments, limiting small samples to concrete observations. In Claude Code it is `/mcp__sociallens__analyze_comments`.

## Downloads and proxies

Files land in `data/downloads/{platform}/{author id}/{post id}_{index}.{ext}`. Bilibili takes the best DASH quality and merges audio and video when ffmpeg is available; Reddit's separate audio track is merged; Toutiao takes the best quality only; YouTube and TikTok go through yt-dlp.

Downloads and yt-dlp follow the system proxy by default (`HTTPS_PROXY`, otherwise the Windows / macOS proxy settings), so they use the same route as the browser. `SOCIALLENS_DOWNLOAD_PROXY=off` disables it; a proxy url overrides it.

## Data retention

The backend prunes by its retention policy every 24 hours (`SOCIALLENS_PRUNE_INTERVAL_H`, 0 disables). By default it only prunes what grows without bound and is not something you browse:

| Data | Kept by default | Environment variable |
|---|---|---|
| Finished tasks (each keeps its full result; the items are in the cache too) | 30 days | `SOCIALLENS_RETAIN_TASKS_DAYS` |
| Platform probe log | 30 days | `SOCIALLENS_RETAIN_HEALTH_DAYS` |
| Recorded captures `raw/` | 30 days | `SOCIALLENS_RETAIN_RAW_DAYS` |
| Download chunks `uploads/` | 1 day | `SOCIALLENS_RETAIN_UPLOADS_DAYS` |
| Redacted failure traces `traces/` | 14 days | `SOCIALLENS_RETAIN_TRACES_DAYS` |
| Cached posts / users / comments, query history, metric snapshots, risk-control hits | forever | `SOCIALLENS_RETAIN_{ITEMS,QUERIES,SNAPSHOTS,RISK_EVENTS}_DAYS` |

0 keeps forever. Downloaded media is never deleted automatically. `backend.log` rotates at 10 MB and keeps 3 old files (`SOCIALLENS_LOG_MAX_MB`, `SOCIALLENS_LOG_BACKUPS`).

## Boundaries

- The backend never touches platform credentials; login state lives only in the browser. The backend binds to 127.0.0.1 only.
- Web pages cannot call the local API: the Host header must be `127.0.0.1` / `localhost` / `[::1]` (blocks DNS rebinding), and under `/api/` browser requests are let through only from the console itself and the extension. Requests started by any other site (a foreign Origin, or `Sec-Fetch-Site` of cross-site / same-site) get 403. curl, MCP and scripts send neither header and are unaffected. To reach the backend under another hostname on purpose, set `SOCIALLENS_ALLOWED_HOSTS=name1,name2`.
- No captcha solving, no risk-control evasion, no login automation.
- Ordinary browsing is not recorded; the interception layer only handles traffic triggered by API tasks.
- Tasks run only in pages the extension opens in its own work window; the user's own tabs are never used for tasks, navigated or closed.

## Development

**Add a platform.** Run `uv run --project backend python scripts/platforms.py new sample_board --name Example --host board.example.org --dry-run` from the repository root. Omit `--dry-run` to generate the adapter, extension, tests, documentation and exact website permissions. A new draft checks only document readiness and has no public reads. After adding the actions, install the extension dependencies and run `uv run --project backend python scripts/platforms.py check` to verify action and host agreement.

```bash
uv run --project backend --extra dev ruff check --config backend/pyproject.toml backend/sociallens backend/tests backend/hatch_build.py scripts/scrub_fixtures.py scripts/e2e_research.py scripts/e2e_setup.py scripts/platforms.py  # backend & script lint
uv run --project backend --extra dev pytest backend/tests -q -rs  # backend tests; a fake extension speaks the real WebSocket protocol
pnpm --dir extension typecheck                 # extension type check
node --test backend/tests/ui_history.test.mjs backend/tests/ui_research.test.mjs backend/tests/ui_setup.test.mjs   # console history, research and coverage checks
pnpm --dir extension test                      # extension unit tests

# real-browser end to end (backend running, extension built; install Playwright's Chromium once)
uv run --project backend --extra dev python -m playwright install chromium
uv run --project backend --extra dev python scripts/e2e_setup.py
uv run --project backend --extra dev python scripts/e2e_research.py  # local temporary data, simulated sites, no login
uv run --project backend --extra dev python scripts/e2e_chrome.py
```

Parser tests use synthetic samples and reviewed recordings in `backend/tests/fixtures/{platform}/`. Tests skip when samples are absent.

1. `scripts/sample_*.py` records locally under `backend/tests/fixtures_raw/`. These responses may include account data. Keep them out of Git.
2. Run `uv run --project backend python scripts/scrub_fixtures.py --structure-only all` for a structural preview. This keeps types and approved field names and replaces unknown keys. Use complete, reviewed samples for parser tests.
3. For supported platforms, run `uv run --project backend python scripts/scrub_fixtures.py {platform}`. It stages candidates in the ignored `backend/tests/fixtures_review/` directory and stops on known credential patterns or detected identifiers left behind. Review the text, links, avatars and account fields manually before copying any file into `fixtures/`. Run `uv run --project backend pytest backend/tests/test_fixture_hygiene.py` before committing.

Adding a platform: copy `docs/platforms/_template.md` and fill in the capability list; write the extension side in `platforms/{platform}/` (URL matching, login detection) and `page/platforms/{platform}.ts` (page actions returning raw JSON); write the backend adapter in `platforms/{platform}/` (capabilities, rate limit, entry URLs) and parsers (pure functions into the unified model); add the host permission to `manifest.json`. Generic page actions for exploration: `echo`, `fetch`, `wait_capture`, `scroll_capture`, `dom_probe`, `list_captures`, `find_scripts`, `read_element`, `click`, `type`.

Restart `uv run sociallens` after backend changes; rebuild with `pnpm build` and reload the extension at `chrome://extensions` after extension changes.

## Docker (backend only)

```bash
docker build -t sociallens-backend backend
docker run --rm -p 127.0.0.1:17800:17800 -v "$PWD/data:/data" sociallens-backend
```

The browser and the extension stay on the host; as long as the port is published on 127.0.0.1 the extension connects to the container by itself. The image ships ffmpeg and yt-dlp. The container cannot see the host's system proxy; pass it with `-e HTTPS_PROXY=http://host.docker.internal:7897` if needed.

## Layout

```
backend/   FastAPI backend: api/ ws/ tasks/ collect/ download/ platforms/ mcp/ models/ storage/ ui/
extension/ MV3 extension: background/ (WS client, tab routing) content/ (bridge) page/ (hooks and page actions) platforms/ popup/ work/
skills/    installable agent skills
docs/      per-platform endpoint notes, skill examples, README images
scripts/   end-to-end test and sampling scripts
data/      runtime files: token, SQLite, recorded samples, downloads, logs (not committed)
```

## License

Published under [PolyForm Noncommercial 1.0.0](LICENSE): free to use, modify and share for personal study, research and hobby projects, and for schools, charities and research institutions, but not for any commercial purpose. Contact the author for a commercial license.

Contributions are welcome; read the contribution grant in [CONTRIBUTING.md](CONTRIBUTING.md) before submitting.

## Disclaimer

**Scope of use.** This project exists for personal learning, technical research and managing your own account data. It must not be used for commercial harvesting, data resale or any other for-profit activity. If you do not intend to use it within these limits, delete it within 24 hours of downloading.

**Lawful use.** You are responsible for complying with the laws of your jurisdiction and the terms of service of each platform. Consequences of unlawful or non-compliant use are yours alone; the project and its author have no part in them.

**Use at your own risk.** The project may contain unknown defects. Automated access may also be flagged by a platform as abnormal, leading to captchas, rate limits, account restrictions or bans; the project keeps request rates deliberately low but cannot rule this out. All risk and loss concerning devices, accounts and data rests with the user.

**No warranty.** The project is provided "as is". The author does not guarantee its accuracy, completeness, timeliness or availability; platform APIs change without notice and features may stop working. The author accepts no liability for any direct or indirect loss arising from its use.

**No affiliation.** The project is not connected to, authorised by or endorsed by any platform mentioned here. Platform names and logos belong to their respective owners and appear only for identification.

**Intellectual property.** The code and documentation are protected by copyright law and the relevant international treaties, and belong to the developer. You may download, use and modify the project within the terms of the [LICENSE](LICENSE), provided you also comply with this disclaimer and applicable law.

**Acceptance.** Using the project's code or features means you have read and accept everything above and voluntarily take on the associated risks and consequences. If you do not agree, do not use it. The developer may revise this disclaimer at any time and has the final say on its interpretation.
