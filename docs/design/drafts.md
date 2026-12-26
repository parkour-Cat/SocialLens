# 设计草案：只存草稿的写入功能

截至 2026-12-13，平台写入仍处于设计阶段。

[platform-drafts](../skills/platform-drafts.md) 已支持按 [14 个平台的公开资料](../skills/platform-research.md)在对话中准备文案，按用户给出的限制做本地文本检查。这一步在下述写入流程之前。当前未创建数据库记录，未接入平台 Spec、创作者后台或草稿箱。文案预览字段只用于检查，不充当下文的 Draft 模型。

## 1. 目标和边界

让 AI（或用户在控制台里）把要发的内容填进各平台的**创作者后台草稿箱**，由用户自己打开草稿检查后点发布。

- **做**：建本地草稿 → 校验 → 推送到平台草稿箱 → 返回平台草稿链接。
- **不做**：点「发布」、定时发布、改已发布内容、删内容、回复或私信。这些动作代码里根本不存在，不靠开关挡。

要守的一条线：**SocialLens 永远不替用户把东西公开出去。** 草稿只有本人能看到，所以出错的代价很小：删掉重来就是了。

## 2. 为什么不直接塞进现有的读取链路

读取链路（`tasks/manager.py` → 扩展 → `parse`）默认假设下面这些，写入都不成立：

| 读取的假设 | 写入的实际情况 |
|---|---|
| 失败可以重试，最坏是多花一次请求 | 超时后状态未知，重试可能存出两份草稿 |
| 结果归一成 Post / User / Comment | 输入各平台差别很大（分区、话题、九图、配乐、图文 HTML） |
| 数据从页面经 WebSocket 回后端 | 视频要从本地盘传给平台，方向相反，体积是 GB 级 |
| 限流按页面加载计数 | 创作者后台风控更严，出事是封号或限流号，不是验证码 |
| MCP 工具都是只读的 | 评论这类不可信内容会进入 AI 的上下文，注入的指令可能借写入工具执行 |

所以写入单独成一个模块，和读取共用的只有扩展连接、标签页池和登录检测。

## 3. 模块划分

```
backend/sociallens/drafts/
  models.py      Draft、DraftStatus、各平台 Spec（校验规则）
  store.py       SQLite 表 drafts，本地草稿是唯一事实来源
  manager.py     推送任务：不自动重试，单独的保守限流，每平台每日上限
  files.py       本地媒体文件登记 + 分块读取（给扩展拉取）
backend/sociallens/platforms/<id>/drafts.py   各平台：validate()、build_steps()
backend/sociallens/api/drafts.py              /api/v1/drafts/...
backend/sociallens/mcp/drafts.py              单独的 MCP server：sociallens-drafts
extension/src/page/platforms/<id>_creator.ts  创作者后台域名上的页面动作
```

- **默认关闭**：配置项 `drafts.enabled = false`。关闭时 `/api/v1/drafts` 返回 404，扩展也不注册创作者后台的动作。
- **单独的 MCP server**：只用读取功能的人不会在工具列表里看到写入工具。要用的人在 MCP 客户端里再加一条 `sociallens-drafts`。

## 4. 草稿模型

本地优先：草稿先存在本地，推送只是把它同步一份到平台。

```
Draft
  id                本地 id
  platform          目标平台（一稿一平台；多平台各建一份，可以从同一份复制）
  title, body
  tags[]            话题 / 标签
  cover             本地文件 id，可空
  media[]           本地文件 id，按顺序
  extra{}           平台专属字段：B 站 tid（分区）/copyright、抖音配乐、公众号作者和摘要……
  status            local | invalid | pushing | saved | failed | unknown
  remote            {draft_id, edit_url}   推送成功后由平台返回
  push_log[]        每次推送尝试：时间、阶段、错误
```

每个平台提供一个 `Spec`，在推送**之前**做校验，比如标题字数、图片张数和比例、视频时长和格式、标签个数、必填的 extra 字段。校验失败时状态是 `invalid`，附上逐条原因，这样 AI 能自己改，不用浪费一次推送。

## 5. 推送流程

1. `validate`：本地按 Spec 校验。
2. `upload`：媒体分块传到平台（见第 6 节）。每块传完记一次进度，中断后从断点续传，已传的块不重传。
3. `save`：调平台的「保存草稿」接口，拿回 draft_id 和编辑页链接。
4. 状态变成 `saved`，返回编辑页链接给用户。

**不自动重试 `save`。** 如果超时：状态记为 `unknown`，提示用户去平台草稿箱看一眼，由用户决定是标记成已保存还是重新推送。`upload` 阶段可以重试，因为它只产生没被引用的文件，不会多出草稿。

## 6. 上传通道（最大的技术风险）

现在数据是页面 → 扩展 → 后端：小数据走 WebSocket（单条上限 16MB），大数据走 `POST /internal/upload`。写入要反方向：

- 后端加 `GET /internal/files/{id}?offset=&length=`，同样校验共享 token，按块读取本地文件。
- 页面动作每次向后台要一块（比如 4–8MB），再 PUT 到平台的分片上传地址。主流平台本身就是分片上传（B 站 upos、字节系的 VOD / ImageX），一块对一块就行。
- 待验证：块怎么从扩展后台传到页面（runtime 消息只走 JSON，要么用 base64，大约多 33% 的体积；要么让 content script 直接从后端拉）。还有页面世界直接请求 127.0.0.1 会被 Chrome 的 Private Network Access 拦，所以必须经扩展转一手。

这一项先在 B 站上做技术验证，确认通道可行之后再铺开到其他平台。

## 7. 安全和风控

- **只存草稿**：见第 1 节，发布动作在代码里不存在。
- **注入防护**：写入工具在单独的 MCP server 里。另外加配置项 `drafts.mcp_push`：关闭时 MCP 只能建、改本地草稿，推送要在控制台里点一下。默认值见第 9 节。
- **限额**：每个平台每天最多推送 N 次（默认 20 次），达到上限就拒绝，不排队。
- **可追溯**：每次推送都记 `push_log`，控制台能看到哪份草稿是哪次对话建的（`source`：mcp / console / api）。
- **风控信号**：沿用读取侧的 captcha / 限流识别。命中后该平台的写入队列暂停，并且不和读取队列互相影响。

## 8. 落地顺序

1. 本地草稿：模型、存储、REST、控制台里的列表和编辑页。不碰平台，可以先给 AI 用来整理稿件。
2. B 站技术验证：上传通道 + 存草稿，只支持视频稿。
3. `sociallens-drafts` MCP server，加上 `drafts.mcp_push` 开关。
4. 小红书（图文）、公众号（图文）：主要是 Spec 和页面动作，通道复用。
5. 抖音、快手、视频号：视情况再加。

## 9. 待定的问题

- `drafts.mcp_push` 的默认值：开着用起来更顺手，关着更安全。倾向默认关闭，在控制台里一键打开。
- 一稿多平台：是用「一份母稿 + 各平台派生」，还是先只做「复制一份」？倾向先做复制。
- 媒体文件：是引用用户本地路径（不复制，省空间），还是导入到 data/ 里（路径稳定）？倾向导入，并沿用现有的保留策略。
