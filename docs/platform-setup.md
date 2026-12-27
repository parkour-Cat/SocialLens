# 接入一个新的只读平台

在仓库根目录操作。需要先装好 uv、Node.js 和 pnpm，在 `extension` 目录运行过 `pnpm install --frozen-lockfile`。

## 1. 预览文件

```sh
uv run --project backend python scripts/platforms.py new sample_board --name 示例论坛 --host board.example.org --dry-run
```

把 `sample_board` 和示例网站替换为实际标识和域名。工具只接受单个明确域名，不能使用通配符、地址路径或端口。去掉 `--dry-run` 后写入文件。已有同名文件或网站权限重叠时会停止。

| 文件 | 需要确认的内容 |
| --- | --- |
| `backend/sociallens/platforms/<id>/` | 频率上限、公开功能、返回内容的解析 |
| `extension/src/platforms/<id>/index.ts` | 域名、登录要求、登录地址和提示 |
| `extension/src/page/platforms/<id>.ts` | 在当前页面实现对应的读取 |
| `extension/manifest.json` | 只申请实际需要的 HTTPS 网站 |
| `backend/tests/test_<id>_parsers.py` | 正常响应、缺字段、空结果和翻页的测试 |
| `docs/platforms/<id>.md` | 资料来源、验证方法、限制和已知问题 |

工具也会更新后端注册表、扩展站点表和页面动作表。生成的 `probe` 只读取文档就绪状态，标记为内部动作。它不会出现在公开功能中，也不会新增定时访问。

## 2. 从一次读取开始

先实现一项低成本的读取。遵守平台访问要求，明确是否必须登录、怎样判断登录和多久可以访问一次。遇到验证码或限流应交给用户处理。只在本机保留原始样本。使用合成数据或逐字段检查过的脱敏副本编写测试。新平台需要在 `scripts/scrub_fixtures.py` 中补充脱敏规则，不能直接提交浏览器录制。

标准功能沿用 `backend/sociallens/platforms/base.py` 中的动作名称和公共模型。扩展动作、后端的 `Capability` 和解析器需要对应。需要支持作品链接时，给 `backend/sociallens/api/resolve.py` 添加精确域名匹配和解析测试。纯后端读取不需要额外的扩展动作，除非配置了浏览器备用路径。

## 3. 检查并验收

```sh
uv run --project backend --extra dev --frozen python scripts/platforms.py check
uv run --project backend --extra dev --frozen pytest backend/tests -q -rs
pnpm --dir extension typecheck
pnpm --dir extension test
pnpm --dir extension build
```

重新加载本次构建的扩展并打开「安装与自检」。用已知有多页文字评论的作品验证搜索、详情、评论、翻页。再次读取相同的评论编号不能证明翻页成功。缺少登录、没有第二页、缺少样本等情况要分别记录，不能根据注册成功推断功能可用。

日常只读操作也会留下最近一次检查时间、数据量和最近成功时间。通过 `sociallens checks --platform sample_board` 查看记录。可在控制台导出筛选结果，不要附带作品分享参数、账号、原始评论或浏览器会话信息。
