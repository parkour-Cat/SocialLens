import { $, esc, api, S, saveBlob, copyText, toast, pname, logo } from "./core.js";
import { Z } from "./i18n.js";
import { loadStatus } from "./status.js";
import { icon, send, sharedLink } from "./research-common.js";
import { names, states, renderRows, connectionHTML, exportChecks, resultsHTML, filterChecks } from "./checks-view.js";

const tabs = { guide: Z("安装向导", "Installation"), checks: Z("功能验证", "Action checks"), updates: Z("版本更新", "Updates") };
const options = data => Object.entries(data).map(([key, label]) => `<option value="${esc(key)}">${esc(label)}</option>`).join("");
const action = (cmd, label) => `<button class="btn sm" type="button" data-copy="${esc(cmd)}">${label}</button>`;
const localCommand = args => (S.status?.source_checkout ? "uv run --project backend sociallens " : "sociallens ") + args;
const command = cmd => `<div class="ck-command"><code>${esc(cmd)}</code>${action(cmd, Z("复制", "Copy"))}</div>`;
const step = (n, title, content) => `<section class="ck-step"><b>${n}</b><div><h2>${title}</h2>${content}</div></section>`;

function installation() {
  const platformList = Object.fromEntries(S.platforms.map(p => [p.id, p.name]));
  return `<div class="ck-panel ck-guide">
    ${step(1, Z("本机服务", "Local service"),
      `<div id="ck-backend"></div><p>${Z("通过插件配置过 Agent 后，下次调用工具即可启动服务。也可以点击插件，复制启动提示词。", "After Agent setup, the next tool call can start the service. You can also copy the start prompt from the extension.")}</p>
      <details id="ck-manual"><summary>${Z("手动启动并打开工作台", "Start and open the workspace manually")}</summary>${command(localCommand("desktop"))}</details>`)}
    ${step(2, Z("连接浏览器扩展", "Connect the extension"), `<p id="ck-agent-ready" hidden>${Z("插件已就绪。点击浏览器工具栏的 SocialLens，选择任务和「虚构演示」，复制提示词试用。接入其他客户端时，选择「配置 Agent」。", "Your extension is ready. Click SocialLens in the browser toolbar, pick a task and select Demo to copy a practice prompt. Choose Connect an Agent for another client.")}</p>
      <div id="ck-extension"></div>
      <div id="ck-install-steps">
      <p>${Z("在地址栏粘贴以下地址，打开开发者模式，点击「加载已解压的扩展程序」，选择含 manifest.json 的文件夹。覆盖旧文件后请点扩展卡片上的刷新。", "Paste this address in the address bar. Turn on Developer mode, choose Load unpacked and select the folder containing manifest.json. Reload the extension if you replaced its files.")}</p>
      ${command("chrome://extensions")}</div>`)}
    ${step(3, Z("检查连接和登录", "Check connection and sign-in"),
      `<div id="ck-live" aria-live="polite"></div><div class="ck-flex"><select id="ck-login" aria-label="${Z("选择平台", "Select platform")}">${options(platformList)}</select><div id="ck-site"></div></div>
      <p>${Z("只需打开要用的平台。按网站提示完成登录或验证，页面每 15 秒刷新一次连接状态。", "Open the site you plan to use and sign in if prompted. Connection status refreshes every 15 seconds.")}</p>`)}
    ${step(4, Z("试读一条作品", "Try a post"),
      `<p>${Z("选择一条确认有多页评论的作品，检查能否读到文字和新记录。也可以先用内置示例熟悉研究功能。", "Use a post with multiple comment pages to check for text and new records. You can also try the offline research example.")}</p>
      <div class="ck-flex"><a class="btn primary" href="#/setup?tab=checks">${Z("开始验证", "Check a post")}</a>
        <a class="btn" href="#/research">${Z("打开创作研究", "Open research")}</a></div>`)}
  </div>`;
}
function loginStatus() {
  const id = $("ck-login")?.value;
  if (!id) return;
  const p = S.status?.platforms?.[id];
  const text = p?.logged_in === true ? Z("已登录", "Signed in")
    : p?.login_required === false ? Z("未登录，可读公开内容", "Signed out, public reads available")
    : p?.logged_in === false ? Z("未登录", "Signed out") : Z("登录状态未知", "Sign-in unknown");
  const link = /^https:\/\//.test(p?.login_url) ? `<a class="btn sm" href="${esc(p.login_url)}" target="_blank" rel="noopener noreferrer">${Z("打开平台", "Open site")} ${icon("external")}</a>` : "";
  $("ck-site").innerHTML = `<span class="ck-platform">${logo(id)}${text}</span>${link}`;
}
export function refreshSetup() {
  if (S.page !== "setup" || !$("ck-connection")) return;
  const status = S.status, ext = status?.extension;
  $("ck-connection").innerHTML = connectionHTML(status);
  if (!$("ck-live")) return;
  $("ck-backend").innerHTML = status ? `<span class="ck-badge ok">${Z("已启动", "Running")} · v${esc(status.backend_version)}</span>` : connectionHTML(null);
  const warnings = ext?.warnings || [];
  const linked = !!ext?.online && !warnings.length && ext.extension_version === status.backend_version;
  $("ck-agent-ready").hidden = !linked;
  $("ck-install-steps").hidden = linked;
  if (linked) {
    $("ck-extension").innerHTML = ext.download_url
      ? `<a download href="${esc(ext.download_url)}">${Z("为其他浏览器下载同版扩展", "Download the extension for another browser")}</a>` : "";
  } else {
    $("ck-extension").innerHTML = ext?.download_url
    ? `<div class="ck-flex"><a class="btn" download href="${esc(ext.download_url)}">${icon("down")}${Z("下载配套扩展", "Download extension")} v${esc(status.backend_version)}</a><span>${Z("解压后再加载", "Extract before loading")}</span></div>`
    : `<p>${Z("当前服务没有附带扩展。使用源码时，从仓库根目录构建，随后加载 extension/dist 文件夹。", "No extension is bundled. Build at the repository root and load the extension/dist folder.")}</p>${command("pnpm --dir extension install --frozen-lockfile\npnpm --dir extension build")}`;
  }
  const missing = warnings.flatMap(w => Object.entries(w.missing || {}).map(([id, acts]) => `${esc(pname(id))} · ${acts.map(a => esc(names[a] || a)).join(" / ")}`));
  $("ck-live").innerHTML = `<div class="ck-flex">${connectionHTML(status)} ${ext?.online ? `<span>${Z("扩展", "Extension")} v${esc(ext.extension_version || "—")}</span>` : ""}
    <a href="#/status">${Z("查看连接详情", "Connection details")}</a></div>
    ${warnings.length ? `<p class="ck-warn">${Z("请重新加载配套扩展。", "Reload the matching extension.")} ${missing.length ? Z("缺少功能", "Missing actions") + " · " + missing.join(" · ") : ""}</p>` : ""}`;
  loginStatus();
}

function verification() {
  return `<section class="ck-panel ck-form">
    <h2>${Z("用作品链接验证", "Check a post URL")}</h2>
    <p>${Z("优先选有多页评论的作品。按顺序读取详情、评论和下一页，填写关键词还会验证搜索。最多四次读取，遇到限流或验证码会停止。", "Use a post with several pages of comments. Check details, comments and a second page. Add a keyword to check search too. Up to four reads, stopping on rate limits or a captcha.")}</p>
    <form id="ck-verify" autocomplete="off"><label>${Z("作品链接或 BV 号", "Post URL or BV ID")}<input name="url" required maxlength="2048" spellcheck="false" placeholder="${Z("粘贴分享链接", "Paste a shared URL")}"></label>
      <label>${Z("搜索关键词（选填）", "Search keyword (optional)")}<input name="keyword" maxlength="100"></label>
      <label class="ck-next"><input type="checkbox" name="next" checked>${Z("验证翻页", "Check next page")}</label>
      <button class="btn primary" type="submit">${icon("play")}${Z("开始验证", "Run checks")}</button></form>
    <div id="ck-result" role="status"></div>
  </section>
  <section class="ck-panel ck-history">
    <div class="ck-flex"><h2>${Z("本机验证记录", "Local check history")}</h2><button id="ck-export" class="btn sm" disabled>${icon("down")}${Z("导出筛选结果", "Export selection")}</button></div>
    <p>${Z("记录来自实际读取和手动验证。首页和翻页分开统计，评论须有文字，翻页须有新记录。仅保存时间、版本、数量和状态，不保存自检输入或原文。", "From local requests and manual checks. First and later pages count separately. Comments require text, later pages require new IDs. The check log excludes your input and raw content.")}</p>
    <div class="ck-flex ck-filters">
      <select aria-label="${Z("按平台筛选", "Filter platform")}" id="ck-platform"><option value="">${Z("全部平台", "All platforms")}</option></select>
      <select aria-label="${Z("按功能筛选", "Filter action")}" id="ck-action">${options({core: Z("搜索、详情和评论", "Search, details & comments"), all: Z("全部功能", "All actions"), ...names})}</select>
      <select aria-label="${Z("按结果筛选", "Filter result")}" id="ck-state">${options({all: Z("全部结果", "All results"), ...states})}</select>
      <span id="ck-total"></span>
    </div><div id="ck-metrics"></div><div id="ck-rows">${Z("正在读取记录…", "Loading checks…")}</div>
  </section>`;
}
function checks(params) {
  let rows = [], filtered = [], revision = 0;
  const form = $("ck-verify"), result = $("ck-result"), platforms = $("ck-platform"), action = $("ck-action"), state = $("ck-state");
  const draw = () => {
    const scope = filterChecks(rows, platforms.value, action.value, "all");
    filtered = filterChecks(scope, "", "all", state.value);
    $("ck-metrics").innerHTML = Object.entries(states).map(([key, title]) => {
      const n = scope.filter(r => r.state === key).length;
      return n ? `<button type="button" data-state="${key}" aria-pressed="${state.value === key}">${title} <b>${n}</b></button>` : "";
    }).join("");
    $("ck-total").textContent = Z(`显示 ${filtered.length} / ${scope.length} 项`, `Showing ${filtered.length} / ${scope.length}`);
    $("ck-rows").innerHTML = renderRows(filtered);
    $("ck-export").disabled = !filtered.length;
  };
  const reload = async (focus = null) => {
    const seq = ++revision;
    try {
      const data = (await api("/health/actions")).data.platforms;
      if (!form.isConnected || seq !== revision) return;
      const selected = focus || platforms.value || (platforms.options.length === 1 && params.get("platform"));
      platforms.innerHTML = options({"": Z("全部平台", "All platforms"), ...Object.fromEntries(Object.entries(data).map(([k, p]) => [k, p.name]))});
      platforms.value = Object.hasOwn(data, selected) ? selected : "";
      rows = Object.values(data).flatMap(p => p.checks);
      if (focus) { action.value = "core"; state.value = "all"; }
      draw();
    } catch {
      if (form.isConnected && seq === revision) {
        $("ck-rows").textContent = Z("记录读取失败，请刷新重试。", "Could not load checks. Try refreshing.");
        $("ck-export").disabled = true;
      }
    }
  };
  for (const el of [platforms, action, state]) el.onchange = draw;
  $("ck-metrics").onclick = e => {
    const key = e.target.closest("[data-state]")?.dataset.state;
    if (key) { state.value = state.value === key ? "all" : key; draw(); }
  };
  $("ck-export").onclick = () => saveBlob("sociallens-checks.json", exportChecks(filtered), "application/json");
  form.onsubmit = async event => {
    event.preventDefault();
    const button = form.querySelector("button");
    if (button.disabled) return;
    button.disabled = true;
    result.textContent = Z("按平台的访问间隔逐项验证中，请稍候…", "Checking steps in order and respecting the site's request interval…");
    try {
      const data = await send("/health/verify", { url: sharedLink(form.elements.url.value, true),
        keyword: form.elements.keyword.value.trim(), check_next: form.elements.next.checked });
      if (!form.isConnected) return;
      result.innerHTML = resultsHTML(data);
      await reload(data.platform);
    } catch (err) {
      result.textContent = err.code === "bad_request" ? Z("请检查作品链接，或等上次验证结束后重试。", "Check the post URL or wait for the previous check to finish.") : err.message;
    } finally { button.disabled = false; }
  };
  reload();
  return () => reload();
}

function updatePage() {
  return `<div class="ck-panel ck-guide">
    ${step(1, Z("检查稳定版", "Check stable releases"), `<p>${Z("点击后只向 SocialLens 的 GitHub 发布页查询版本，不上传平台数据，也不会自动安装。", "Only release metadata is requested from GitHub. Nothing is installed and no site data is sent.")}</p>
      <button class="btn" id="ck-update">${icon("refresh")}${Z("检查更新", "Check for updates")}</button><div id="ck-update-result" role="status"></div>`)}
    ${step(2, Z("按需开启自动更新", "Opt in to automatic updates"),
      `<p>${Z("先停止运行中的服务，再在终端执行。每次用此命令启动时，都会核对新版后端和配套扩展的文件校验值，再用 uv 在独立目录安装并试启动。失败时保留原版本。", "Stop your server first. Each launch with this command checks both files, installs the release separately with uv and tests startup. Failed updates keep the existing version.")}</p>
      ${command(localCommand("desktop --auto-update"))}
      <p>${Z("只更新 desktop 启动的服务，原来的命令行、源码和 MCP 仍保留。更新后，在 chrome://extensions 加载终端显示的 extension 文件夹，或从安装向导下载配套扩展。", "Only the desktop server changes. Your CLI, source and MCP installation stay in place. Load the extension folder printed in the terminal in chrome://extensions, or download it in Installation.")}</p>`)}
    ${step(3, Z("回到上一个版本", "Use the previous version"), `<p>${Z("停止服务后执行，再运行 sociallens desktop。回退只切换程序版本，不还原数据。", "Stop the server, run this, then run sociallens desktop. This switches the application version without restoring data.")}</p>${command(localCommand("update --rollback"))}`)}
  </div>`;
}
async function checkUpdate() {
  const button = $("ck-update"), result = $("ck-update-result");
  button.disabled = true;
  result.textContent = Z("正在查询…", "Checking…");
  try {
    const data = await send("/updates/check", {});
    result.innerHTML = data.available ? `${Z("有新版本", "New release")} <a href="${esc(data.url)}" target="_blank" rel="noopener noreferrer">v${esc(data.latest)} ${icon("external")}</a>`
      : Z("当前版本已是最新或高于已发布版本。", "You're on the latest or a newer local version.");
  } catch {
    result.textContent = Z("暂时无法确认可用版本。请检查网络或稍后重试，当前安装未改变。", "Could not confirm a release. Check the network or try later. Nothing changed.");
  } finally { button.disabled = false; }
}

export function showSetup(params) {
  const tab = Object.hasOwn(tabs, params.get("tab")) ? params.get("tab") : "guide";
  $("main").innerHTML = `<div class="wrap ck" translate="no">
    <div class="ph"><div><div class="eyebrow">SOCIALLENS · v${esc(S.status?.backend_version || "—")}</div><h1>${Z("安装与自检", "Setup & checks")}</h1></div>
      <div class="stats"><span id="ck-connection"></span><button id="ck-refresh" class="btn sm">${icon("refresh")}${Z("刷新状态", "Refresh")}</button></div></div>
    <nav class="ck-tabs">${Object.entries(tabs).map(([k, title]) => `<a href="#/setup?tab=${k}" ${k === tab ? 'aria-current="page"' : ""}>${title}</a>`).join("")}</nav>
    ${tab === "checks" ? verification() : tab === "updates" ? updatePage() : installation()}</div>`;
  const reload = tab === "checks" ? checks(params) : null;
  if ($("ck-login")) $("ck-login").onchange = loginStatus;
  if ($("ck-update")) $("ck-update").onclick = checkUpdate;
  document.querySelector(".ck").onclick = e => {
    const value = e.target.closest("[data-copy]")?.dataset.copy;
    if (value) copyText(value);
  };
  $("ck-refresh").onclick = async e => {
    const button = e.currentTarget;
    button.disabled = true;
    try { await loadStatus(); } catch { toast(Z("无法连接本机服务", "Server unavailable"), true); }
    if (!button.isConnected) return;
    refreshSetup();
    await reload?.();
    button.disabled = false;
  };
  refreshSetup();
}
