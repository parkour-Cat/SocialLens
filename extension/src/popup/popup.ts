import { classify, examples, exampleText, isExample, issueText, makePrompt, manualSteps, releasePage,
  type Client, type Connection, type Intent, type Example } from "./onboarding";
import { PLATFORM_ICONS } from "../shared/icons";
import type { ExtStatus, PopupToBg } from "../shared/messages";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

const LOGOS: Record<string, { bg: string; mark: string }> = {
  bilibili: { bg: "#00A1D6", mark: "B" },
  xiaohongshu: { bg: "#FF2442", mark: "红" },
  douyin: { bg: "#161823", mark: "抖" },
  kuaishou: { bg: "#FF4906", mark: "快" },
  weixin_mp: { bg: "#07C160", mark: "公" },
  weixin_channels: { bg: "#FA9D3B", mark: "视" },
  youtube: { bg: "#FF0000", mark: "▶" },
  x: { bg: "#000000", mark: "X" },
  reddit: { bg: "#FF4500", mark: "r/" },
  zhihu: { bg: "#0066FF", mark: "知" },
  tiktok: { bg: "#010101", mark: "T" },
  instagram: { bg: "#E1306C", mark: "ig" },
  linkedin: { bg: "#0A66C2", mark: "in" },
  toutiao: { bg: "#ED4040", mark: "头" },
};

// ---- i18n: the popup is written in Chinese; English comes from this dictionary. Language follows
// the browser UI language (chrome.i18n), overridable with localStorage sl_lang = "zh" | "en".
const LANG: "zh" | "en" = (() => {
  try {
    const v = localStorage.getItem("sl_lang");
    if (v === "zh" || v === "en") return v;
  } catch {
    /* storage unavailable */
  }
  const ui = (chrome.i18n?.getUILanguage?.() || navigator.language || "").toLowerCase();
  return ui.startsWith("zh") ? "zh" : "en";
})();
const EN: Record<string, string> = {
  "通用 Agent": "Any local Agent", "其他 Agent": "Other Agent", "预览提示词": "Preview prompt",
  "插件已连接本机服务": "Local service connected", "配置 Agent": "Connect an Agent",
  "粘贴到本机 Agent，让它完成配置": "Paste into an Agent running on this computer",
  "保持浏览器打开，连接后回到这里": "Keep your browser open. Return here when connected",
  "正在检查本机服务…": "Checking the local service…", "打开工作台": "Open workspace", "重新检测": "Check again",
  "手动安装": "Manual setup", "查看同版发布包 ↗": "Matching release ↗", "安装 uv ↗": "Install uv ↗", "平台连接": "Sites",
  "备用令牌（通常留空，请勿发给 Agent）": "Fallback token (normally blank, never share with your Agent)",
  "选择任务": "Choose a task", "选择 Agent": "Choose an Agent", "提示词": "Agent prompt",
  "资料来源": "Source", "我的任务": "My task", "虚构演示": "Demo",
  "已连接": "connected", "当前页面": "Current page", "页": "tabs", "无法联系 background": "Cannot reach the background script", "登录后后端才能使用这个页面": "Sign in first, then the backend can use this page",
  "连接中…": "Connecting…", "打开控制台": "Open console", "重连": "Reconnect", "高级设置": "Advanced", "后端地址": "Backend address", "留空即可": "leave empty", "保存并连接": "Save and connect",
  "Token（通常不需要，仅当后端提示扩展 ID 不匹配时填 data/token 的内容）": "Token (normally not needed; only when the backend reports an extension id mismatch, paste the content of data/token)",
  "后端未启动": "backend not running", "已登录": "signed in", "未登录": "not signed in", "后端未连接，此页暂时不能用": "Backend not connected; this page cannot be used yet", "后端可以在这个页面里执行请求": "The backend can run requests in this page", "已暂停": "paused", "录制中": "recording", "去登录 ↗": "Sign in ↗", "恢复": "Resume",
  "B 站": "Bilibili", "小红书": "Xiaohongshu", "抖音": "Douyin", "快手": "Kuaishou", "公众号": "WeChat Official Accounts", "视频号": "WeChat Channels", "知乎": "Zhihu", "今日头条": "Toutiao",
  "打开 bilibili.com，右上角登录（扫码或账号密码）": "Open bilibili.com and sign in at the top right (QR code or password)", "打开 douyin.com，右上角登录，用抖音 App 扫码": "Open douyin.com, sign in at the top right by scanning with the Douyin app", "打开 instagram.com 登录（需要能访问 Instagram 的网络）": "Sign in at instagram.com (needs a network that can reach Instagram)", "打开 kuaishou.com，右上角登录，用快手 App 扫码": "Open kuaishou.com, sign in at the top right by scanning with the Kuaishou app", "打开 linkedin.com 登录": "Sign in at linkedin.com", "打开 reddit.com 登录（不登录也能看公开内容，登录后才有个人首页流）": "Sign in at reddit.com (public content works signed out; the home feed needs an account)", "打开 tiktok.com 登录（需要能访问 TikTok 的网络；不登录也能看部分公开内容）": "Sign in at tiktok.com (needs a network that can reach TikTok; some public content works signed out)", "打开 toutiao.com，点右上角登录（不登录也能看公开内容）": "Open toutiao.com and sign in at the top right (public content works signed out)", "打开 channels.weixin.qq.com（视频号网页版），用微信扫码登录": "Open channels.weixin.qq.com and sign in by scanning with WeChat", "打开 mp.weixin.qq.com（公众号后台），用微信扫码登录你自己的公众号；公域搜索和文章列表都走这个后台": "Open mp.weixin.qq.com (the Official Accounts backstage) and sign in to your own account with WeChat; search and article lists go through this backstage", "打开 x.com 登录（几乎所有页面都要求登录）": "Sign in at x.com (nearly every page requires it)", "打开 xiaohongshu.com，用小红书 App 扫码登录": "Open xiaohongshu.com and sign in by scanning with the Xiaohongshu app", "打开 youtube.com，用 Google 账号登录（不登录也能看公开内容）": "Open youtube.com and sign in with a Google account (public content works signed out)", "打开 zhihu.com，扫码或账号登录（几乎所有内容都要求登录）": "Open zhihu.com and sign in by QR code or password (nearly everything requires it)",
};
const t = (s: string): string => (LANG === "en" ? (EN[s] ?? s) : s);
function translateStatic(): void {
  if (LANG !== "en") return;
  document.documentElement.lang = "en";
  for (const element of document.querySelectorAll("[aria-label]")) {
    element.setAttribute("aria-label", t(element.getAttribute("aria-label") || ""));
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const k = (n.nodeValue ?? "").trim();
    if (k && EN[k]) n.nodeValue = n.nodeValue!.replace(k, EN[k]);
  }
  for (const el of Array.from(document.querySelectorAll<HTMLElement>("[placeholder]"))) {
    const v = el.getAttribute("placeholder") ?? "";
    if (EN[v]) el.setAttribute("placeholder", EN[v]);
  }
}
translateStatic();

function send<T = unknown>(msg: PopupToBg): Promise<T> {
  return chrome.runtime.sendMessage(msg) as Promise<T>;
}

// Icons are inlined data URIs (src/shared/icons.ts): no request, no fade, nothing to flicker.
function logoEl(id: string, small = false): HTMLElement {
  const l = LOGOS[id] ?? { bg: "#666", mark: "?" };
  const el = document.createElement("span");
  el.className = `plogo${small ? " sm" : ""}`;
  el.style.background = l.bg;
  const ico = PLATFORM_ICONS[id];
  if (ico) {
    const img = document.createElement("img");
    img.src = ico;
    img.alt = "";
    img.className = "ok";
    el.appendChild(img);
  } else {
    el.textContent = l.mark;
  }
  return el;
}

let lastRendered = "";

function consoleUrl(backendUrl: string): string {
  try {
    const u = new URL(backendUrl);
    return `${u.protocol === "wss:" ? "https" : "http"}://${u.host}/ui/`;
  } catch {
    return "http://127.0.0.1:17800/ui/";
  }
}

const Z = (zh: string, en: string) => LANG === "zh" ? zh : en;
const version = chrome.runtime.getManifest().version;
const intentSelect = $<HTMLSelectElement>("intent");
const clientSelect = $<HTMLSelectElement>("client");
const demo = $<HTMLInputElement>("demo");
const promptBox = $<HTMLTextAreaElement>("prompt");
const copy = $<HTMLButtonElement>("copy");
const preview = $<HTMLDetailsElement>("preview");
const manual = $("manual");
const reconnect = $<HTMLButtonElement>("reconnect");
let current: Connection | null = null;
let currentDefault: Intent | null = null;
const labels: Record<Exclude<Intent, Example>, [string, string]> = {
  install: [Z("安装与配置", "Set up"), Z("复制安装提示词", "Copy setup prompt")],
  start: [Z("启动服务", "Start service"), Z("复制启动提示词", "Copy start prompt")],
  upgrade: [Z("升级后台", "Upgrade server"), Z("复制升级提示词", "Copy upgrade prompt")],
  extension: [Z("更新插件", "Update extension"), Z("复制更新提示词", "Copy update prompt")],
  configure: [Z("配置 Agent", "Connect Agent"), Z("复制配置提示词", "Copy connection prompt")],
  repair: [Z("诊断与修复", "Troubleshoot"), Z("复制修复提示词", "Copy repair prompt")],
};
try {
  const saved = localStorage.getItem("sl_agent");
  if (Array.from(clientSelect.options).some(o => o.value === saved)) clientSelect.value = saved!;
} catch { /* the default will work without local storage */ }

function updatePrompt() {
  if (!current) return;
  const intent = intentSelect.value as Intent;
  const prompt = makePrompt(intent, clientSelect.value as Client, current, version, LANG, demo.checked);
  if (promptBox.value !== prompt) {
    promptBox.value = prompt;
    $("notice").textContent = "";
  }
  const task = isExample(intent);
  clientSelect.hidden = task;
  $("source-mode").hidden = !task;
  $("task-hint").hidden = !task;
  if (task) {
    $("task-hint").textContent = demo.checked ? exampleText(intent, LANG).demo
      : Z("把提示词粘贴给 Agent。还没有素材？试试虚构演示。", "Paste the prompt into your Agent. No material yet? Try a demo.");
    $("copy-label").textContent = demo.checked ? Z("复制演示提示词", "Copy demo prompt") : Z("复制任务提示词", "Copy task prompt");
  } else {
    $("copy-label").textContent = labels[intent][1];
  }
  $("agent-help").hidden = currentDefault !== "example" || intent === "configure";
}
intentSelect.onchange = updatePrompt;
$("source-mode").onchange = updatePrompt;
$("configure").onclick = () => {
  intentSelect.value = "configure";
  updatePrompt();
  clientSelect.focus();
};
clientSelect.onchange = () => {
  try { localStorage.setItem("sl_agent", clientSelect.value); } catch { /* optional preference */ }
  updatePrompt();
};
copy.onclick = async () => {
  const value = promptBox.value;
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
    if (promptBox.value === value) $("notice").textContent = Z("已复制，粘贴到本机 Agent 对话中即可。", "Copied. Paste it into a local Agent chat.");
  } catch {
    preview.open = true;
    promptBox.focus();
    promptBox.select();
    $("notice").textContent = Z("请手动复制下方已选中的提示词。", "Copy the selected prompt manually.");
  }
};

function showManual(show: boolean) {
  manual.hidden = !show;
  $("manual-toggle").setAttribute("aria-expanded", String(show));
}
$("manual-toggle").onclick = () => showManual(manual.hidden);

function showAssistant(state: Connection) {
  const intent = classify(state, version);
  const ready = intent === "example";
  const titles: Partial<Record<Intent, string>> = {
    install: Z("让 Agent 帮你完成安装", "Let your Agent finish setup"),
    start: Z("让 Agent 启动本机服务", "Restart your local service"),
    upgrade: Z("后台需要升级", "Update your server"),
    extension: Z("请更新浏览器插件", "Update the extension"),
    repair: issueText(state.problem, LANG) || Z("需要检查连接", "Check the connection"),
    configure: Z("配置 Agent", "Connect an Agent"), example: Z("已就绪", "Ready"),
  };
  const descriptions: Partial<Record<Intent, string>> = {
    install: Z("暂未连接本机服务。复制下面的提示词，交给能在这台电脑上运行命令的 Agent。它会先检查已有安装。", "No local connection yet. Copy the prompt to an Agent that can run commands on this computer. It will check for an existing installation first."),
    start: Z("这台电脑曾连接成功。先让 Agent 找到并启动已有服务，已有数据会保留。", "This browser connected before. Ask your Agent to locate and start your existing installation."),
    upgrade: Z("插件版本较新。让 Agent 核对版本并升级本机服务。", "Your extension is newer. Ask your Agent to check and upgrade the server."),
    extension: Z("本机服务版本较新。请从原渠道更新插件，再重新检测。", "Your server is newer. Update the extension from its original source and check again."),
    repair: state.problem === "worker" ? Z("请重新打开插件或在扩展管理页重新加载。", "Reopen the popup or reload the extension.")
      : Z("先点「重新检测」。如果仍未连接，将修复提示词交给本机 Agent 排查。", "Choose Check again. If the problem persists, give the repair prompt to your local Agent."),
  };
  current = state;
  if (intent !== currentDefault) {
    const choices: Intent[] = [intent, "repair"];
    if (ready) choices.splice(1, 0, ...examples, "configure");
    if (intent === "install" || intent === "start") choices.push("start", "install");
    intentSelect.replaceChildren(...[...new Set(choices)].map(key =>
      new Option(isExample(key) ? exampleText(key, LANG).title : labels[key][0], key)));
    currentDefault = intent;
    intentSelect.disabled = intentSelect.length === 1;
    preview.open = false;
    showManual(false);
    $("notice").textContent = "";
  }
  $("loading").hidden = true;
  $("assistant").hidden = false;
  $("welcome").textContent = titles[intent] || "";
  const pair = (intent === "upgrade" || intent === "extension")
    ? Z(`插件 v${version}，后台 v${state.backendVersion}。`, `Extension v${version}, service v${state.backendVersion}. `) : "";
  $("explain").textContent = pair + (descriptions[intent] || "");
  $("intro").hidden = ready;
  $("next").hidden = state.connected || intent === "repair";
  $("privacy").textContent = Z("只在点击时复制，不含网页内容、账号或令牌。", "Copied only on request. No page data, accounts or tokens.");
  $("open").hidden = !state.connected;
  $("sites").hidden = !state.connected;
  const canInstall = state.port != null && (intent === "install" || intent === "start");
  $("manual-toggle").hidden = !canInstall;
  if (canInstall) {
    $("manual-text").textContent = Z("已安装请直接用第二行。首次安装需先装 uv，并确认下方版本已发布。", "Already installed? Use only the second line. Otherwise install uv and confirm the matching release is available first.");
    $("commands").textContent = manualSteps(version, state.port);
    $<HTMLAnchorElement>("release").href = releasePage(version);
  } else showManual(false);
  const conn = $("conn");
  const level = ready ? "ok" : state.connected || intent === "repair" ? "warn" : "neutral";
  conn.className = `pill ${level}`;
  const dot = document.createElement("span");
  dot.className = `dot ${level}`;
  conn.replaceChildren(dot, state.connected ? `${ready ? t("已连接") : Z("待检查","Check")} · v${version}` : Z("未连接", "Offline"));
  updatePrompt();
}

function render(s: ExtStatus): void {
  // Only touch the DOM when something changed: rebuilding the list every poll makes it flicker.
  const key = JSON.stringify(s);
  if (key === lastRendered) return;
  lastRendered = key;
  showAssistant(s);
  const sites = Object.values(s.platforms);
  const signedIn = sites.filter(p => p.logged_in).length;
  const publicSites = sites.filter(p => !p.logged_in && !p.login_required).length;
  $("site-count").textContent = Z(`${signedIn} 个已登录 · ${publicSites} 个公开可读`, `${signedIn} signed in · ${publicSites} public`);

  // the tab the user is looking at
  const cur = $("current");
  if (s.currentTab && s.connected) {
    cur.hidden = false;
    const holder = $("cur-logo");
    holder.replaceWith(Object.assign(logoEl(s.currentTab.platform, true), { id: "cur-logo" }));
    $("cur-title").textContent = `${t("当前页面")}：${t(s.currentTab.name)} · ${s.currentTab.logged_in ? t("已登录") : t("未登录")}`;
    $("cur-sub").textContent = !s.connected ? t("后端未连接，此页暂时不能用") : s.currentTab.logged_in || !s.currentTab.login_required ? t("后端可以在这个页面里执行请求") : t("登录后后端才能使用这个页面");
  } else {
    cur.hidden = true;
  }

  // things that need the user: paused queues, lost backend
  const alerts = $("alerts");
  alerts.innerHTML = "";
  for (const q of s.alerts ?? []) {
    const a = document.createElement("div");
    a.className = "alert";
    const mins = Math.ceil(q.paused_for_s / 60);
    a.textContent = Z(`${q.name} 已暂停，还剩 ${mins} 分钟。请在网页完成验证再恢复。`, `${t(q.name)} paused for ${mins} min. Complete verification before resuming.`);
    const btn = document.createElement("button");
    btn.className = "small";
    btn.textContent = t("恢复");
    btn.onclick = async () => {
      btn.disabled = true;
      await send({ type: "popup.resume", platform: q.platform });
      setTimeout(refresh, 500);
    };
    a.appendChild(btn);
    alerts.appendChild(a);
  }

  const list = $("platforms");
  list.innerHTML = "";
  for (const [id, p] of Object.entries(s.platforms)) {
    const el = document.createElement("div");
    el.className = "plat";
    const paused = (s.alerts ?? []).some((a) => a.platform === id);
    const dot = document.createElement("span");
    dot.className = `dot ${paused ? "warn" : p.logged_in || !p.login_required ? "ok" : "neutral"}`;
    const name = document.createElement("span");
    name.textContent = t(p.name || id);
    const tabs = document.createElement("span");
    tabs.className = "tabs";
    tabs.textContent = paused ? t("已暂停") : p.logged_in ? (p.tab_ids.length ? `${p.tab_ids.length} ${t("页")}` : "—") : p.login_required ? t("未登录") : Z("公开可读", "Public");
    const right = document.createElement("span");
    if (!p.logged_in && p.login_required) {
      const a = document.createElement("a");
      a.href = p.login_url;
      a.target = "_blank";
      a.title = t(p.login_hint);
      a.textContent = t("去登录 ↗");
      right.appendChild(a);
    } else {
      right.className = "tabs";
      right.textContent = p.recording ? t("录制中") : "";
    }
    el.append(dot, logoEl(id, true), name, tabs, right);
    list.appendChild(el);
  }

  $("build").textContent = `v${version}`;
  $("build").title = s.build;
  const urlInput = $<HTMLInputElement>("backendUrl");
  if (!urlInput.value) urlInput.value = s.backendUrl;
  $("open").onclick = () => chrome.tabs.create({ url: consoleUrl(s.backendUrl) });
}

let refreshing = false;
async function refresh(): Promise<void> {
  if (refreshing) return;
  refreshing = true;
  try {
    const status = await send<ExtStatus | null>({ type: "popup.status" });
    if (!status) throw new Error("extension unavailable");
    render(status);
  } catch {
    lastRendered = "";
    $("current").hidden = true;
    $("alerts").replaceChildren();
    showAssistant({ connected: false, seen: false, problem: "worker", port: null, backendVersion: null });
  } finally {
    refreshing = false;
  }
}

$("save").addEventListener("click", async () => {
  const backendUrl = $<HTMLInputElement>("backendUrl").value.trim();
  const token = $<HTMLInputElement>("token").value.trim();
  try {
    await send({ type: "popup.save", backendUrl, token });
    $<HTMLInputElement>("token").value = "";
    $("error").textContent = "";
  } catch {
    $("error").textContent = t("无法联系 background");
  }
  setTimeout(refresh, 600);
});

$("reconnect").addEventListener("click", async () => {
  reconnect.disabled = true;
  try {
    if (!current?.connected) await send({ type: "popup.reconnect" });
    await new Promise(resolve => setTimeout(resolve, 350));
    await refresh();
  } catch {
    await refresh();
  } finally { reconnect.disabled = false; }
});

void refresh();
setInterval(refresh, 2000);
