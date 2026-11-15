# {平台名} 平台笔记

平台标识：`{platform}`
站点：
风险等级：low / medium / high
默认策略：navigate / call
限速：请求间隔 N 秒，随机延迟 ±M 秒，每分钟上限 K
登录态检测：

## 能力清单

编码前先填这张表。状态：planned、recording、done、unsupported。

| action | 状态 | 策略 | 说明 |
|---|---|---|---|
| search_posts | planned | | |
| search_users | planned | | |
| get_post | planned | | |
| get_comments | planned | | |
| get_user | planned | | |
| get_user_posts | planned | | |
| get_feed | planned | | |
| get_trending | planned | | |
| get_my_favorites | planned | | |
| download | planned | | |

前八个是通用动作，每个都有自己的 REST 路由和 MCP 工具，各平台映射方式相同。这个平台独有的动作（比如 get_my_favorites）不另开路由或工具：在 `Capability` 里写上 `params`（参数名对应一句说明），列表类动作再写 `kind`（posts / users / comments），它就自动出现在 `get_capabilities` 和 MCP `list_platforms` 的 extra_actions 里，通过 `POST /{platform}/actions/{action}` 和 MCP 的 `run_action` 调用。只给内部用的动作（echo、取流地址、调试探针）标 `internal=True`。

## 接口映射

录制样本后再填。每个 action 一节。

### {action}

- 触发方式：跳转到哪个 URL，或在页面里调用什么。
- 平台接口：URL 模式，方法。
- 样本文件：`backend/tests/fixtures/{platform}/{action}_*.json`
- 字段映射：平台字段 → 统一模型字段。
- 分页：cursor 编码什么。
- 已知坑：

## 下载

- 媒体地址从哪个字段取。
- 必需请求头。
- 是否加密、是否音视频分离。

## 变更记录

| 日期 | 变化 |
|---|---|
