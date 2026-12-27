// In-memory reports survive tab switches. Only an explicit save writes to the library.
import { esc, go, on, saveBlob, S, toast, xs } from "./core.js";
import { Z } from "./i18n.js";
import { samplePost, sampleSites } from "./demo.js";
import { saveDialog } from "./library.js";
import { flattenReports, quotePager, reportHTML, reportText, topicsHTML, topicsText } from "./report-view.js";
import { icon, platformName, problem, send, sharedLink, tagsOf } from "./research-common.js";

const SITES = ["xiaohongshu", "douyin", "bilibili", "youtube"];
const samples = { report: {}, topics: {} };
const example = Z("虚构示例 · 未访问真实平台", "Fictional example · No site was accessed");
let selectedPost;

on("rsAnalyzePost", (item, pid) => {
  if (samples.report.busy) return toast(Z("上一份报告仍在生成，请稍后重试。", "A report is in progress."), true);
  selectedPost = { platform: pid, post_id: String(item.id), xsec_token: xs(item) || undefined };
  go("research", { tab: "report" });
});

function settings(isTopic) {
  const numeric = (name, label, value, max) => `<label>${label} <span class="num">1–${max}</span>
    <input class="field" type="number" required min="1" max="${max}" name="${name}" value="${value}"></label>`;
  return `<details class="rs-options"><summary>${icon("settings")}${Z("采样与关键词", "Sampling & keywords")}</summary>
    <div class="rs-settings">
      ${isTopic ? numeric("posts", Z("每站作品", "Posts per site"), 1, 3) : `<label>${Z("B 站排序", "Bilibili order")}
        <select name="mode" class="field"><option value="3">${Z("热门", "Popular")}</option><option value="2">${Z("最新", "Newest")}</option></select></label>`}
      ${numeric("limit", Z("每篇条数上限", "Records per post"), isTopic ? 40 : 200, isTopic ? 200 : 1000)}
      ${numeric("pages", Z("每篇页数上限", "Pages per post"), isTopic ? 2 : 20, isTopic ? 5 : 100)}
      <label>${Z("特别关注的词", "Focus terms")}<input class="field" name="focus" maxlength="330" placeholder="${Z("最多 8 个，用逗号分隔", "Up to 8, comma-separated")}"></label>
    </div>
    <p class="rs-caption">${Z("采样上限仅用于在线读取。关注词也用于导入的摘要，单个词最多 40 字。", "Sampling limits apply to live reads. Focus terms (40 characters each) also apply to imports.")}</p>
  </details>`;
}

function starter(isTopic) {
  const caption = isTopic
    ? Z("各站用同一个关键词搜索，再读取作品下的评论。展开每条线索，就能看见哪些说法相同，哪些意见相反。", "Search each site for the same topic and inspect the actual comments behind shared and conflicting requests.")
    : Z("同一个人连问 5 次，和 3 个人分别提问，代表的需求不同。展开报告可以逐条核对原话和反对意见。", "Five requests from one person and three from different people tell different stories. Check the quotes behind each idea.");
  return `<div class="rs-starter rs-box"><div>
    <div class="eyebrow">${Z("示例预览", "EXAMPLE")}</div>
    <h2>${isTopic ? Z("同一话题，四个平台都在问什么？", "What do audiences ask across sites?") : Z("哪一个问题值得再拍一期？", "Which question deserves a follow-up?")}</h2>
    <p>${caption}</p>
    <button type="button" class="btn" data-demo>${icon("play")}${Z("查看示例", "Try example")}</button></div>
    <div class="rs-preview">${isTopic ? SITES.map(site => `<div class="rs-line">${platformName(site)}<span class="sp"></span><span>${({ xiaohongshu: Z("剪辑模板", "Templates"), douyin: Z("音量", "Volume"), bilibili: Z("字幕导出", "Subtitle export"), youtube: Z("快捷键", "Shortcuts") })[site]}</span></div>`).join("")
    : [[Z("调色", "Color grading"), 5, 1], [Z("字幕导出", "Subtitle export"), 3, 3]].map(([label, count, authors]) => `<div>
        <div class="rs-line"><b>${label}</b><span class="sp"></span>${Z(`${count} 条主评 · ${authors} 个账号`, `${count} requests · ${authors} accounts`)}</div>
        <span class="rs-bars"><i style="width:${count * 20}%"></i><i style="width:${authors * 20}%"></i></span></div>`).join("")}</div>
    </div>`;
}

function formHTML(isTopic) {
  const title = isTopic ? Z("跨平台选题研究", "Cross-platform research") : Z("一键评论分析", "Comment report");
  const hint = isTopic ? Z("输入选题，例如 旅行短片剪辑", "Enter a topic, e.g. travel video editing") : Z("粘贴作品链接、分享文字或 BV 号", "Paste a post URL, share text or BV ID");
  const action = isTopic ? Z("研究选题", "Compare") : Z("开始分析", "Analyze");
  const online = S.status?.extension?.online;
  const offline = Z("扩展未连接，可先看示例或导入摘要。", "Extension offline. Try an example or import digests.");
  const details = isTopic ? Z("每站默认选取首篇作品，读取最多 40 条评论。", "By default, up to 40 comments on the first post per site.")
    : Z("默认最多读取 200 条评论。原话可单独收藏。", "Up to 200 comments by default. Save individual quotes.");
  return `<form class="rs-box rs-composer rs-stack">
    <div class="rs-line"><label for="rs-target"><h2>${title}</h2></label><span class="sp"></span>
      <button type="button" class="btn sm ghost" data-import>${icon("upload")}${Z("导入摘要", "Import digests")}</button>
      <input type="file" accept=".json,application/json" hidden ${isTopic ? "multiple" : ""}></div>
    <div class="rs-query"><div class="rs-input">${icon(isTopic ? "search" : "link")}
      <input id="rs-target" aria-label="${hint}" type="${isTopic ? "search" : "text"}" name="target" placeholder="${hint}" required maxlength="${isTopic ? 120 : 2000}" autocomplete="off" spellcheck="false"></div>
      <button class="btn primary" type="submit">${icon("research")}${action}</button></div>
    ${isTopic ? `<div class="rs-line rs-choices">${SITES.map(pid => `<label><input type="checkbox" name="sites" checked value="${pid}">${platformName(pid)}</label>`).join("")}</div>` : ""}
    <div class="rs-subline"><span class="rs-caption">${online ? details : offline}</span>${settings(isTopic)}</div>
    <span role="alert"></span>
  </form>`;
}

function useResult(button, state) {
  const r = state.reports[Number(button.dataset.report)];
  const prefix = state.demo ? example + "\n\n" : "";
  if (button.dataset.quote) {
    const q = r.quotes.find(c => c.ref === button.dataset.quote);
    if (q) saveDialog({ kind: "comment", platform: r.platform, post_id: r.post.id, url: r.post.url,
      title: (state.demo ? Z("示例 · ", "Example · ") : "") + q.ref + " · " + q.text.slice(0, 56),
      content: q.text, note: prefix + [r.post.title, q.ref].filter(Boolean).join(" · ") });
    return;
  }
  const cross = (button.dataset.export || button.dataset.saveReport) === "topics";
  const content = prefix + (cross ? topicsText(state.result) : reportText(r));
  if (button.dataset.export) {
    saveBlob(`sociallens-${button.dataset.export}-${Date.now()}.md`, content, "text/markdown;charset=utf-8");
  } else {
    const label = cross ? Z("跨平台研究", "Research") : Z("评论报告", "Comment report");
    const subject = cross ? state.result.keyword : r.post.title || r.post.id;
    saveDialog({ kind: "report", title: [label, subject].filter(Boolean).join(" · "), content,
      ...(!cross && { platform: r.platform, post_id: r.post.id, url: r.post.url }) });
  }
}

async function readFiles(files, isTopic) {
  if (isTopic ? files.length < 2 || files.length > 12 : files.length !== 1) {
    throw new Error(Z("单篇报告需选择 1 份摘要，选题研究需同时选择 2 至 12 份不同作品的摘要。", "Choose 1 digest for a report or 2–12 different posts for comparison."));
  }
  if (files.some(f => f.size > 4 * 1024 * 1024)) throw new Error(Z("每份 JSON 摘要不得超过 4 MB。", "Each JSON digest must be under 4 MB."));
  try {
    return await Promise.all(files.map(async f => JSON.parse(await f.text())));
  } catch { throw new Error(Z("无法读取文件，请使用 SocialLens 评论摘要 JSON。", "Choose valid SocialLens comment digest JSON files.")); }
}

export function showAnalysis(root, tab) {
  const isTopic = tab === "topics", state = samples[tab];
  root.innerHTML = formHTML(isTopic) + '<div class="rs-stack" data-result aria-live="polite"></div>';
  const form = root.querySelector("form"), output = root.querySelector("[data-result]");
  const fileInput = form.querySelector("[type=file]");
  const target = form.elements.target;
  if (state.fields) {
    for (const [name, value] of Object.entries(state.fields)) form.elements.namedItem(name).value = value;
    form.querySelectorAll("[name=sites]").forEach(i => i.checked = state.sites.includes(i.value));
  }

  let pager;
  function paint() {
    pager = quotePager();
    form.querySelectorAll("input,select,button").forEach(el => el.disabled = !!state.busy);
    form.querySelector("[role=alert]").textContent = state.error || "";
    if (state.busy) {
      output.innerHTML = `<div class="rs-box rs-line rs-busy" role="status"><span class="spin"></span>
        ${Z("正在整理评论，切换页面后可回来看结果。", "Gathering comments. You can return to this tab later.")}
        <a class="rs-link" href="#/tasks">${Z("查看任务", "Tasks")}</a></div>`;
      return;
    }
    if (!state.result) { output.innerHTML = starter(isTopic); return; }
    const status = state.error ? Z("以下保留上次的结果", "Previous results shown") : state.demo ? example : state.imported ? Z("来自导入的评论摘要", "From imported digests") : Z("本次在线读取", "Live sample");
    output.innerHTML = `<div class="rs-line rs-caption"><span>${status}</span><span class="sp"></span>
      <button class="btn ghost sm" data-clear>${icon("close")}${Z("清空结果", "Clear results")}</button></div>`
      + (isTopic ? topicsHTML(state.result, pager.show) : reportHTML(state.result, 0, pager.show));
  }
  state.paint = () => { if (root.isConnected) paint(); };
  async function analyze({ post, files, demo = false } = {}) {
    if (state.busy) return;
    const fields = new FormData(form);
    state.fields = Object.fromEntries([...fields].filter(([key]) => key !== "sites"));
    state.sites = fields.getAll("sites");
    state.busy = true;
    state.error = "";
    paint();
    try {
      const focus = demo ? [] : tagsOf(fields.get("focus"));
      if (focus.length > 8 || focus.some(t => t.length > 40)) throw new Error(Z("最多 8 个关注词，每个不超过 40 字。", "Up to 8 terms of 40 characters each."));
      const digests = files ? await readFiles(files, isTopic) : demo ? (isTopic ? sampleSites() : [samplePost()]) : null;
      const keyword = (demo ? Z("示例 · 旅行短片剪辑", "Example · Travel edits") : fields.get("target").trim()) || Z("导入的作品", "Imported posts");
      let path = "/research/" + tab;
      let body = { limit: Number(fields.get("limit")), max_pages: Number(fields.get("pages")), focus };
      if (digests) {
        if (isTopic) path = "/research/compare";
        body = isTopic ? { keyword, digests, focus } : { digest: digests[0], focus };
      } else if (isTopic) {
        if (!state.sites.length) throw new Error(Z("请至少选择一个平台。", "Choose at least one site."));
        if (!fields.get("target").trim()) throw new Error(Z("请输入选题。", "Enter a topic."));
        Object.assign(body, { keyword, posts_per_platform: Number(fields.get("posts")), platforms: state.sites });
      } else {
        Object.assign(body, post || { url: sharedLink(fields.get("target"), true) });
        if (body.url) state.fields.target = target.value = body.url;
        if (!post || post.platform === "bilibili") body.mode = Number(fields.get("mode"));
      }
      const result = await send(path, body);
      if (demo && isTopic) result.source = "example";
      Object.assign(state, { result, reports: isTopic ? flattenReports(result) : [result], demo, imported: !!files });
    } catch (err) { state.error = problem(err); }
    finally { state.busy = false; state.paint(); }
  }
  form.onsubmit = e => { e.preventDefault(); analyze(); };
  form.querySelector("[data-import]").onclick = () => fileInput.click();
  fileInput.onchange = () => {
    const files = [...fileInput.files];
    fileInput.value = "";
    if (files.length) analyze({ files });
  };
  output.onclick = e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.moreQuotes) {
      b.insertAdjacentHTML("beforebegin", pager.next(b.dataset.moreQuotes));
      b.remove();
    } else if (b.hasAttribute("data-demo")) analyze({ demo: true });
    else if (b.hasAttribute("data-clear")) {
      state.result = state.reports = state.error = null;
      state.fields = null;
      target.value = "";
      paint();
      target.focus();
    } else if (b.dataset.report != null) useResult(b, state);
  };
  if (!isTopic && selectedPost) {
    target.value = "";
    const post = selectedPost;
    selectedPost = undefined;
    analyze({ post });
  } else paint();
}
