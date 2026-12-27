# SocialLens 插件数据与权限说明

适用范围为 0.5.1 的浏览器插件、配套本机服务和 Agent 接入。公开发布前，请核对商店中的开发者身份和支持渠道。

## 什么时候使用哪些数据

- 打开插件时，它检查与本机服务的连接，默认地址为 `127.0.0.1:17800`。插件通过浏览器判断支持站点的登录标志，向配置的服务发送平台标识、登录状态、是否需要登录、标签页编号、版本和功能清单。此检查不需要读取帖子或评论。
- 复制提示词时，插件使用预先写好的模板、版本号、任务、选中的客户端和本机端口。它不读取剪贴板，不把当前网页内容、网址、账户、Cookie 值、令牌或服务原始报错拼进提示词。仅在你点击复制后写入剪贴板。你自行决定是否粘贴给 Agent。
- “虚构演示”提示词引导 Agent 通过 `get_skill_example` 或 `sociallens skill demo` 读取安装包内的样本。这两个操作不读取用户的收藏、追踪记录或网页。选择“我的任务”后，实际读取范围取决于你交给 Agent 的任务。用云端模型处理本地资料时，相关摘录也可能发送到模型服务商。
- 浏览器本地保存插件配置、上次成功连接的本机端口、语言和客户端偏好。高级设置的备用令牌保存在浏览器扩展本地存储中。若另行设置服务地址，扩展会连接你指定的服务，可能向该服务传输任务数据和备用令牌。只连接你信任的服务。
- 执行任务时，插件在支持站点使用当前浏览器登录状态，处理与任务相关的页面和接口结果。可能包括搜索词、作者、帖子、评论、视频和下载链接。扩展使用登录标志判断状态，开发诊断可返回 Cookie 名称、域名和有效期等元数据。诊断不会返回 Cookie 值。请勿分享账号凭证。
- 本机服务可保存查询、任务结果、缓存、选题、关注记录、笔记、下载文件、日志和故障信息。开启录制会额外保存接口样本，其中可能有个人信息。只有在了解范围时才开启录制。先检查内容再导出或分享。
- 调用 Agent 工具会把相应结果交给你选择的客户端。使用云端模型时，相关内容可能发送到该服务商。评论摘要默认隐藏昵称，但正文、链接和其他工具的结果仍可能包含个人信息。网站、模型、软件分发及依赖下载服务有各自的数据处理规则。安装与检查更新会联系相应的软件来源。

## 浏览器权限

| 权限 | 用途 |
| --- | --- |
| `storage` | 保存扩展配置和连接记录。 |
| `tabs` | 判断支持的网站、当前页和工作标签页，管理执行任务的标签页。 |
| `cookies` | 在声明的站点检查登录标志，支持上文说明的本地诊断。 |
| `alarms` | 定期检查连接并回收空闲的工作标签页。 |
| `scripting` | 扩展安装或重载后，让已打开的匹配站点重新接入扩展。 |
| 网站访问 | 仅申请清单列出的支持站点和本机 HTTP 地址，用于执行用户请求、查看队列状态和连接本机服务。站点列表见 [manifest.json](../extension/manifest.json)。 |

## 保留、删除与控制

- 普通安装的数据目录默认为 `~/.sociallens/`，源码环境默认使用项目的 `data/`。支持自定义目录。缓存、查询历史、知识库和下载不会因卸载插件自动消失。任务结果、诊断和录制等有各自的清理周期，见[默认保留策略](../README.md#数据保留)。
- 可以在工作台管理数据、关闭追踪或录制，在浏览器管理页停用或删除插件，在 Agent 设置中移除 SocialLens。停止服务及移除工具的方法见[安装指南](../INSTALL_AGENT.md#停止和撤销)。彻底清除本地文件前，先停止服务并备份仍需保留的资料。发给其他服务的内容须按该服务的控制方式管理。
- 可以通过[项目问题反馈](https://github.com/parkour-Cat/SocialLens/issues)提出不含敏感信息的问题。不要公开上传原始样本、账号信息、令牌、带个人参数的链接或完整日志。

## English summary

The extension connects to the service you configure, by default on this computer. It reports platform sign-in indicators, tab IDs, version and capabilities. It uses supported-site access to carry out tasks with your current browser session. Login checks use cookie markers. Developer diagnostics can report cookie metadata without values. The extension retains preferences, connection information and any optional fallback token locally. Use only a trusted service address.

Copying a prompt uses fixed templates, version, chosen task, client and local port. It does not read the clipboard or insert current page content, account data, cookies or credentials. You choose whether to share it with an Agent. Tool results, including potentially identifying content, go to your chosen Agent and may reach its cloud provider. Supported websites receive requests when you use their features. Installation and update checks contact software distribution services.

The local service can retain retrieved content, history, task results, downloads, notes, logs and optional recordings. Review data before exporting it. Remove unwanted records in the console and review the [retention settings](../README.en.md#data-retention). Removing the extension does not erase the local service's files or data already shared with another provider. For public support use [project issues](https://github.com/parkour-Cat/SocialLens/issues) without posting private information.
