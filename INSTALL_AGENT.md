# SocialLens 安装与验收指南

给在浏览器所在电脑上运行的 Agent。用户已经装了插件，目标是复用或安装同版本的本机服务，在当前 Agent 中连接工具和技能，并验证可用性。下文以插件 **0.5.1**、默认端口 **17800** 为例。先以插件提示词中的实际版本、端口和用户选定的客户端为准。如果本地指南与插件版本不同，请找对应版本的指南。

## 先确认范围

- 使用当前用户权限。只能远程对话、没有本机命令权限，或运行在另一台机器、WSL 或隔离容器中且无法访问浏览器所在的系统时，先说明限制。请用户在浏览器同一系统的本机 Agent 中粘贴原提示词。
- 仅配置当前客户端。通用提示词里的 `CLIENT` 要替换成 `codex`、`claude`、`openclaw` 或 `other`。不能确定自己是哪种客户端时先问用户。不要凭电脑上装了哪些程序猜。
- 只检查 SocialLens。不要查看浏览器资料、账号、Cookie、令牌、聊天记录或无关文件。不要打印配置文件、环境变量或完整服务日志。不要在网页里执行安装命令。登录、验证码、系统提权和系统启动项由用户决定。
- 默认地址为 `http://127.0.0.1:17800`。使用其他本机端口时，在每条 `sociallens agent` 子命令后加 `--port 端口号`。高级设置指向其他地址、地址错误或不清楚目标时，先确认，避免另外启动默认服务。

## 1. 判断现状

用 `sociallens --version` 或 `uv tool list` 中的 SocialLens 项核对已有版本。旧版可能不支持 `--version`。没有命令时也要检查默认工具目录或当前项目的既有安装。避免直接执行没有参数的 `sociallens`，它会以前台模式启动。

已装新版时，先用 `sociallens agent check --client codex` 读取本机状态，按实际客户端修改最后一项。命令输出 JSON，失败也会给出可用的检查结果。旧版本可只读查询本机 `/api/v1/status` 的版本和扩展状态，不跟随重定向，不发送凭证。

| 发现的情况 | 应对 |
| --- | --- |
| 同版已安装，服务离线 | 已配置工具时先试 `status`。只需启动时用 `sociallens agent start`。需要配置时直接进入第 3 步。 |
| 服务与插件匹配 | 复用服务。只补齐当前 Agent 缺少的配置。 |
| 端口被占用、超时、拒绝连接或响应不明 | 检查端口、插件高级设置和原启动方式。不要结束别的程序或绕过校验。 |
| 本机服务或安装版本比插件新 | 保留新版。请用户从原来源更新并重新加载插件。 |
| 服务或已安装版本偏旧 | 先准备已校验的同版文件，再按下节升级。 |
| 插件未连上 | 确认浏览器已开、插件已启用、地址端口匹配。点击“重新检测”，必要时在扩展管理页重新加载。 |
| 插件版本或功能不全 | 检查其他浏览器窗口、资料目录是否还运行旧插件。刷新配套插件后复查。 |

## 2. 只在缺失或需要升级时安装

1. 文件名必须准确匹配 `sociallens-0.5.1-py3-none-any.whl`。先检查用户明确提供的同版目录、当前项目的 `backend/dist/v0.5.1` 或 `backend/dist`、当前目录和用户下载目录中的 `sociallens-local-v0.5.1` 或同名 zip。仅处理这些指定文件。用户已解压时优先复用。不要递归搜索磁盘。
2. 仅使用用户确认来源的本地试用包或[官方发布](https://github.com/parkour-Cat/SocialLens/releases)。本地文件对照同包 `SHA256SUMS-0.5.1.txt` 中对应文件的 SHA-256，Windows 可用 `Get-FileHash -Algorithm SHA256 -LiteralPath .\sociallens-0.5.1-py3-none-any.whl`。同包校验只能发现文件损坏，不能证明来源。公开版按 [v0.5.1 发布信息](https://api.github.com/repos/parkour-Cat/SocialLens/releases/tags/v0.5.1) 中同名资产的 `digest` 校验。若缺失、版本不一致、校验失败或来源不明，停止安装并说明原因。不要退回旧版、第三方镜像或直接执行远程脚本。
3. 缺少 uv 时参考 [uv 安装指南](https://docs.astral.sh/uv/getting-started/installation/) 采用用户级安装。先检查本机 Python 3.12 和网络可用性。首次安装需要解析依赖，试用包不包含全部 Python 依赖。
4. 新安装时切到已校验的文件所在目录，执行下列命令。若新装命令没有加入当前 PATH，用 `uv tool dir --bin` 定位本次安装的命令，或在新终端重试。

```sh
uv tool install --python 3.12 ./sociallens-0.5.1-py3-none-any.whl
sociallens --version
```

升级时先确认旧服务没有活动任务、采集和下载。用原来的启动方式停止旧服务。由本版 Agent 启动的服务可以用 `sociallens agent stop` 正常停止。前台启动的服务由用户在原窗口停止。若 Agent 占用待更新的运行环境，请用户先断开该工具。确认使用的是同一个 uv 工具环境后，才可在上述安装命令中加 `--force`，保留已有可选依赖，例如 `--with yt-dlp --with curl-cffi`。保留原数据目录，不删数据库或用户配置。源码环境、桌面管理版和其他安装来源请走原更新路径，避免安装第二套。

## 3. 配置所选 Agent

只运行对应的一行。配置过程中会启动或复用本机服务，不会添加系统开机启动项。

```sh
sociallens agent setup --client codex
sociallens agent setup --client claude
sociallens agent setup --client openclaw
sociallens agent setup --client other
```

前三种方式通过各自的官方命令注册名为 `sociallens` 的本机工具，并为所选客户端安装五个技能。`comment-insights` 分析指定作品的评论，`sociallens-topics` 从关键词找选题，`sociallens-tracking` 复盘已有账号记录，`sociallens-library` 核查本地收藏，`platform-drafts` 写多平台草稿。新装默认位置分别是 `~/.codex/skills`、`~/.claude/skills`、`~/.openclaw/skills`。支持 `CODEX_HOME`、`CLAUDE_CONFIG_DIR`、`OPENCLAW_HOME` 和 `OPENCLAW_STATE_DIR`。Codex 已在 `~/.agents/skills` 安装的同名技能会在原位置检查和更新，不重复安装。参见 [Codex MCP](https://developers.openai.com/codex/mcp/)、[Claude Code MCP](https://code.claude.com/docs/en/mcp) 和 [OpenClaw MCP](https://docs.openclaw.ai/cli/mcp/registry)。

- 默认在首次调用需要后台的工具时启动本机服务。`get_skill_example` 只读随包的虚构示例。若用户明确希望连接工具时就启动，可在首次配置时添加 `--start-on-connect`。两种模式都需要 Agent 支持启动本机命令。后台启动后可以独立运行。
- 从旧版本升级后，再运行所选客户端的 `agent setup`。`skills_outdated` 表示有旧版副本。安装器会补齐缺少的技能，并核对安装时记录的文件清单，仅自动替换内容未改动的托管副本。
- 对于已确认接入的客户端，`modified_copy` 表示检测到本地改动。其余技能可以继续补装，`skill_conflict` 会保留到用户解决冲突为止。请查看 `data.agent.skills` 分项说明，不要重复执行安装。
- 同名配置不匹配、技能被改过、客户端命令缺失或无法确认写入时，保留原文件。汇报冲突位置和处理选择，取得同意再修改。不要直接覆盖、删除或替换用户的配置。
- `other` 会返回 `manual_setup` 和 `data.agent.config.mcpServers.sociallens`、`skill_sources`。按当前客户端的本机工具设置方式合并这一项和所需技能。不要覆盖整个配置。手动配置的客户端无法从 SocialLens 命令直接判断是否已接入。
- 无需 Agent 时，使用 `sociallens agent start` 后由用户点击插件里的“打开工作台”。

## 4. 实际验收

1. 执行 `sociallens agent check --client codex`，替换成实际客户端。手动接入的客户端可先用 `sociallens agent check` 检查服务和插件。服务刚启动时给插件几秒钟重连，可在 30 秒内重试。检查 `data.server.state`、`data.server.extension.state`、`data.browser_ready` 和 `data.agent.state`。`setup` 成功表示已启动并写好配置，插件可能仍在连接。
2. 在当前 Agent 的工具列表里确认 SocialLens，调用 `status` 和 `list_platforms`。若工具列表还没刷新，提示用户重新连接工具或新开 Agent 会话，并给出需要再次执行的两项检查。`session: unverified` 代表命令行无法证明当前对话已经调通。不要把注册成功当成实际调用成功。
3. 用 `get_skill_example()` 确认能列出五个技能，试读 `get_skill_example(skill="sociallens-topics")`，确认 `data.synthetic` 为真。未刷新工具时可用 `sociallens skill list` 和 `sociallens skill demo sociallens-topics` 检查安装包内容，注明仍未验证会话。演示不访问平台或读取个人收藏。内置清单只证明安装包包含这些任务。请在客户端自己的技能列表中确认五项均已加载，必要时重新打开会话。若仍有缺项，运行 `sociallens skill status --target codex`（替换成实际客户端）核对位置和冲突情况。没有查到客户端列表时，注明尚未验证。
4. 只汇报版本、连接情况、技能状态、是否实测调通、公开可读与需登录的平台和下一步。`unknown` 表示仍未报告。登录提示仅供参考，具体内容能否读取取决于网站。不要为验收访问真实平台、发帖、做登录操作或采集内容。

## 停止和撤销

用 `sociallens agent stop` 请求停止本流程启动且空闲的服务。后续 Agent 使用需要后台的工具会唤起它。需要永久停用时，先在当前客户端中移除由本流程创建的 `sociallens` 条目，保留其他来源的设置。确认技能没有被用户修改后再移除相应副本。若是 uv 独立安装，可由用户确认后执行 `uv tool uninstall sociallens`。保留用户数据。浏览器扩展由用户在扩展管理页删除。
