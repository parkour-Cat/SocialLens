# SocialLens 插件上架准备

目前提供本地加载版。商店草稿只用于开发者提交前检查。它不含后台安装文件，不替代本地试用包。实际发布须由项目所有者确认。

## 建议展示文案

**SocialLens**　让本机 Agent 在你的浏览器中查看支持站点，分析评论，整理创作资料。

点击插件查看连接情况。首次使用时，把可预览的提示词粘贴到能在这台电脑上执行命令的 Agent。连接后可以选择分析评论、找选题、复盘账号变化、核对收藏或写多平台草稿。先用随包的虚构样本试一遍，也可以直接打开本机工作台。

需要另行安装同版本的本机服务，首次安装需要联网。支持 Codex、Claude Code 和 OpenClaw 的本机客户端，以及可手动接入的其他客户端。某些站点需要你在浏览器登录。登录、验证码与授权由你本人完成。工具结果可能由你选择的模型服务商处理。请阅读[数据与权限说明](extension-privacy.md)。

## 构建和分发

在仓库根目录运行。先构建 `extension/dist` 并把其中的八个文件打包到同版扩展 zip 根目录，再通过 `SOCIALLENS_EXTENSION_ZIP` 将该文件嵌入 wheel。完整构建见[发布工作流](../.github/workflows/release.yml)。

```sh
uv run --project backend --frozen python scripts/package_extension.py --dist backend/dist --store-dir backend/dist/store
uv run --project backend --extra dev --frozen python scripts/e2e_onboarding.py --screenshots backend/dist/onboarding
```

- `sociallens-local-v0.5.1.zip` 给试用用户。在 Chrome 加载其中的 `extension` 文件夹。插件和安装文件来自同一次构建，附指南与校验清单。
- `sociallens-extension-v0.5.1.zip` 供手动加载和桌面更新。压缩包根目录是插件文件，保留开发版固定公钥。
- `store/sociallens-store-draft-v0.5.1.zip` 仅用于上传草稿。包含插件文件和各尺寸图标，移除了开发用的 `key`。**不能把这个草稿直接当作已配对的发布版发给用户。**

## 发布前逐项核对

1. 使用所有者账户上传候选草稿，取得商店真实扩展 ID。按 Chrome 的[扩展 ID 与公钥说明](https://developer.chrome.com/docs/extensions/reference/manifest/key)核对。当前开发 ID 为 `ngpcmljglingphokjangbhkalkjiddbi`。若不同，在测试服务中将真实 ID 加到 `SOCIALLENS_EXTRA_EXTENSION_IDS`。在发布给普通用户的配套后台中固定允许该真实 ID，保留本地版本的兼容性，重新构建并实测。不要开放任意来源，不要把备用令牌放进提示词。
2. 将同版 wheel、试用包、扩展、校验文件和 `INSTALL_AGENT.md` 准备为官方版本资产。确认标签、GitHub 元数据摘要、安装指南和下载地址对普通用户可用。未发布的版本只能走可信的本地文件路径。
3. 提供可公开访问的隐私说明、支持与删除数据渠道。核对[用户数据政策](https://developer.chrome.com/docs/webstore/program-policies/user-data)、商店表单、隐私说明和实际行为。解释站点、标签页、Cookie、脚本注入、本机服务和第三方 Agent 的数据处理。明确单一用途，不声称平台官方授权。
4. 按[图片要求](https://developer.chrome.com/docs/webstore/images)核对 128 像素图标、1280 × 800 的无个人数据截图和宣传图片，检查浅色、深色和英文界面。根据[上传准备说明](https://developer.chrome.com/docs/webstore/prepare)核对清单、权限、脚本和版本。
5. 用商店分发给测试用户的版本在干净浏览器中验证安装、启动、重连、版本不一致、权限拒绝、登录提示、手动复制和卸载。使用本机测试账户，勿上传用户会话或真实平台内容。核对后由所有者决定是否提交审核。

## 审核员操作

准备同版测试服务和可在本机执行命令的 Agent。首次点击插件应显示“复制安装提示词”。可以预览确认内容，也可按 [INSTALL_AGENT.md](../INSTALL_AGENT.md) 手动安装并运行 `sociallens agent start`。保持浏览器打开，再次点击插件。连接成功后打开工作台，进入“创作研究”，使用内置示例验证界面，无需提供任何社交平台密码。运行 `sociallens agent stop` 后，插件应展示启动提示。完整测试还需对商店实际 ID 做连接验证。
