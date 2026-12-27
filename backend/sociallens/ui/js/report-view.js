// Each reference belongs to exactly one post. The same identifiers can occur on another site.
import { collectSummary, esc, fmtN, pname } from "./core.js";
import { Z, ZH } from "./i18n.js";
import { icon, platformName, problem, sourceLink } from "./research-common.js";

const copy = {
  small_sample: Z("可读主评不足 20 条", "Fewer than 20 readable top-level comments"),
  concentrated: Z("重复文本或发言集中，独立线索不足", "Repeated wording or a concentrated discussion"),
  missing_rows: Z("摘要缺少部分原话", "Some source comments are missing"),
  interrupted: Z("采集未正常结束", "Collection was interrupted"),
};
const EN_THEMES = { "字幕导出": "Subtitle export", "调色": "Color grading", "同步": "Sync", "视频导出": "Video export", "背景音乐": "Background music", "时间戳": "Timestamps", "价格": "Price",
  "素材": "Media assets", "字幕": "Subtitles", "模板": "Templates", "音量": "Volume", "兼容性": "Compatibility",
  "快捷键": "Shortcuts", "购买渠道": "Where to buy", "续航": "Battery life", "地址": "Location", "尺码": "Sizing",
  "安装": "Installation", "退款": "Refunds", "配方": "Recipes", "更新时间": "Update schedule" };
const name = t => !ZH && Object.hasOwn(EN_THEMES, t.label) ? EN_THEMES[t.label] : t.label;
const like = q => q.likes == null ? Z("赞数未知", "Likes unknown") : Z(`${q.likes} 赞`, `${q.likes} likes`);
const title = r => r.post.title || r.post.id || Z("评论报告", "Comment report");
const cite = q => [q.ref, q.author_ref, q.reply ? Z("回复", "Reply") + (q.parent_ref ? " " + q.parent_ref : "") : "", like(q), q.time].filter(Boolean).join(" · ");
const note = r => r.limited
  ? Z("样本有限", "Limited sample") + " · " + r.limitations.map(x => copy[x]).join(Z("，", ", ")) + Z("。先核实具体问题，暂不排序选题。", ". Verify specific requests before ranking topics.")
  : !r.stats.top_level_accounts ? Z("缺少账号标记，只能核对留言条数，无法判断来自多少个账号。", "Without account references, only comment counts can be checked.")
  : Z("按本篇可区分的提问账号数整理，回复和赞数不计入人数。", "Grouped by distinct accounts on this post. Replies and likes do not count as people.");
const clarity = Z("本地规则归类，可能漏掉隐含表达。平台总数可能含未展开的回复。", "Local rules may miss implicit requests. Reported totals may include unexpanded replies.");
const counts = t => Z(`${t.roots} 条主评 · ${t.accounts} 个账号`, `${t.roots} top-level · ${t.accounts} accounts`)
  + (t.unknown_accounts ? Z(` · 另有 ${t.unknown_accounts} 条账号未知`, ` · ${t.unknown_accounts} unidentified`) : "");
const actionLabel = t => t.action === "candidate" ? Z("选题候选", "Topic candidate")
  : t.action === "counter" ? Z("不同意见", "Counterpoint") : Z("待核实", "Lead");
function draft(t) {
  if (t.action !== "candidate") return "";
  const ideas = {
    "字幕导出": Z("字幕怎么单独导出？从找到入口到检查字幕文件", "How to find the subtitle export option and check the resulting file"),
    "调色": Z("同一段素材，逐步对比调色前后", "Color grading one clip, step by step"),
    "同步": Z("同步卡在哪一步？用两台设备逐项排查", "Where does sync get stuck? A two-device walkthrough"),
    "价格": Z("价格怎么算？按不同使用场景算一笔账", "What does it cost in different use cases?"),
    "兼容性": Z("哪些设备能用？按机型和版本核对兼容情况", "Checking compatibility by device and version"),
    "购买渠道": Z("去哪里买？核对渠道和售后条件", "Where to buy and what support to check"),
    "配方": Z("配方实测，从用量到容易出错的步骤", "Testing a recipe, from quantities to common mistakes"),
  };
  const title = Object.hasOwn(ideas, t.label) ? ideas[t.label]
    : Z(`“${name(t)}”答疑，逐条核对读者的问题`, `Answering audience questions about ${name(t)}`);
  return Z("选题草稿", "Draft idea") + " · " + title;
}

function actionText(t) {
  const n = name(t);
  if (t.action === "counter") return Z("核对留言是否在反对、纠正或补充，避免误判成需求。", "Check whether these comments disagree or correct an assumption.");
  if (!t.roots) return Z("只在回复中看到这条线索，先看它所回应的主评。", "Only seen in replies. Look at the parent discussion first.");
  if (t.opposition.length) return Z(`对“${n}”存在不同说法，先核对适用条件，再决定是否展开。`, `Check the different views on “${n}” before proceeding.`);
  if (t.action === "candidate") return Z(`可围绕“${n}”做一次演示，用下面的具体提问安排步骤。`, `Use the questions below to plan a walkthrough of “${n}”.`);
  if (t.roots > 1 && t.accounts === 1 && !t.unknown_accounts) return Z("这些主评来自同一账号，先回复一次确认具体需求。", "These requests came from one account. Clarify what they need first.");
  return Z(`先用一条回复核实“${n}”的具体困难。`, `Clarify the specific difficulty with “${n}” in a reply.`);
}

function quoteHTML(q, reportIndex) {
  return `<article class="rs-quote"><div class="rs-line"><span class="rs-ref">${esc(q.ref)}</span>
      ${q.author_ref ? `<span>${esc(q.author_ref)}</span>` : ""}${q.reply ? `<span>${Z("回复", "Reply")} ${esc(q.parent_ref)}</span>` : ""}
      <span>${esc(like(q))}</span><span>${esc(q.time)}</span><span class="sp"></span>
      <button type="button" class="rs-icon" aria-label="${Z("收藏原话", "Save quote")} ${esc(q.ref)}" title="${Z("收藏原话", "Save quote")}" data-quote="${esc(q.ref)}" data-report="${reportIndex}">${icon("library")}</button>
    </div><p>${esc(q.text)}</p></article>`;
}

function evidence(refs, quotes, reportIndex) {
  return refs.map(ref => quotes.get(ref)).filter(Boolean).map(q => quoteHTML(q, reportIndex)).join("");
}

// A large comparison can reference a quote in three different views. Only
// build the first few visible cards for each list. Exports still use all rows.
export function quotePager() {
  const pending = new Map();
  let sequence = 0;
  function next(key, count = 50) {
    const part = pending.get(key);
    if (!part) return "";
    const { refs, quotes, reportIndex, start } = part;
    const end = Math.min(start + count, refs.length);
    const rows = evidence(refs.slice(start, end), quotes, reportIndex);
    if (end === refs.length) {
      pending.delete(key);
      return rows;
    }
    part.start = end;
    const left = refs.length - end;
    return rows + `<button type="button" class="btn sm rs-more" data-more-quotes="${key}">${Z(`展开更多原话（剩余 ${left} 条）`, `More quotes (${left} left)`)}</button>`;
  }
  function show(refs, quotes, reportIndex) {
    const key = String(++sequence);
    pending.set(key, { refs, quotes, reportIndex, start: 0 });
    return next(key, 12);
  }
  return { show, next };
}

function metrics(r) {
  const s = r.stats;
  return `<div class="rs-metrics">${[
    [Z("实际读取", "Records read"), s.fetched], [Z("有文字的主评", "Text roots"), s.top_level_with_text],
    [Z("随页回复", "Replies"), s.replies], [Z("主评可区分账号", "Known accounts"), s.top_level_accounts],
    [Z("平台显示总数", "Reported total"), s.reported_total],
  ].map(([label, n]) => `<div><span>${label}</span><b class="num">${n == null ? "–" : Number(n).toLocaleString("en-US")}</b></div>`).join("")}</div>`;
}

const tools = (type, index) => `<div class="rs-line rs-export">
  <button class="btn sm" data-export="${type}" data-report="${index}">${icon("down")}${Z("导出报告", "Export")}</button>
  <button class="btn sm primary" data-save-report="${type}" data-report="${index}">${icon("library")}${Z("存入知识库", "Save report")}</button>
</div>`;

export function reportHTML(r, reportIndex = 0, render = evidence) {
  const s = r.stats, c = r.collect, quotes = new Map(r.quotes.map(q => [q.ref, q]));
  const ceiling = Math.max(1, ...r.themes.map(t => t.roots));
  const issues = [r.post_error, c.error].filter(Boolean).map(e => problem(e)).join(" · ");
  const stopping = [collectSummary(c) || Z("未记录停止原因", "No stop reason recorded"),
    c.pages != null ? Z(`读取 ${c.pages} 页`, `${c.pages} pages`) : "",
    c.limit ? Z(`上限 ${c.limit} 条 / ${c.max_pages || "–"} 页`, `Limit ${c.limit} records / ${c.max_pages || "–"} pages`) : "",
    s.top_level_without_author_ref ? Z(`${s.top_level_without_author_ref} 条主评账号未知`, `${s.top_level_without_author_ref} top-level authors unknown`) : "",
  ].filter(Boolean);
  return `<article class="rs-report rs-stack">
    <section class="rs-box rs-summary">
      <div class="rs-line">${platformName(r.platform)}${sourceLink(r.post.url)}<span class="sp"></span>${tools("report", reportIndex)}</div>
      <h2>${esc(title(r))}</h2>${metrics(r)}
      <div class="rs-caption">${esc(stopping.join(" · "))}</div>
      ${issues ? `<p class="rs-warning">${esc(issues)}</p>` : ""}
    </section>
    <section class="rs-box">
      <div class="rs-line"><h2>${r.limited ? Z("留言线索", "Leads") : Z("需求与选题", "Requests & ideas")}</h2>
        <span class="sp"></span><span class="rs-key"><i></i>${Z("主评", "Top-level")}<i></i>${Z("可区分账号", "Known accounts")}</span></div>
      <p class="${r.limited ? "rs-warning" : "rs-caption"}">${esc(note(r))}</p>
      ${r.themes.map((t, i) => `<details class="rs-theme" ${i === 0 ? "open" : ""}>
        <summary><span class="rs-theme-name">${esc(name(t))}<small class="rs-pill ${t.action === "candidate" ? "rs-good" : ""}">${actionLabel(t)}</small>
        ${t.opposition.length && t.support.length ? `<small class="rs-pill rs-debate">${Z("有分歧", "Mixed")}</small>` : ""}</span>
        <span class="rs-bars"><i style="width:${100 * t.roots / ceiling}%"></i><i style="width:${100 * t.accounts / ceiling}%"></i></span>
        <span class="rs-counts">${counts(t)}</span></summary>
        <div class="rs-evidence">${draft(t) ? `<p class="rs-draft">${esc(draft(t))}</p>` : ""}<p>${esc(actionText(t))}</p>
        ${t.support.length ? `<h4>${Z("提问和需求", "Requests")} · ${t.support.length}</h4>${render(t.support, quotes, reportIndex)}` : ""}
        ${t.opposition.length ? `<h4 class="rs-counter">${Z("不同意见与已解决的情况", "Counterpoints and possible resolutions")} · ${t.opposition.length}</h4>${render(t.opposition, quotes, reportIndex)}` : ""}
        </div></details>`).join("") || `<p class="rs-empty-text">${r.quotes.length ? Z("没有识别出明确的请求。可直接核对下方原话。", "No clear request detected. Review the comments below.") : Z("本次没有读到可核对的文字，不能判断是否存在需求。", "No text to review. Demand is unknown.")}</p>`}
      <p class="rs-caption">${clarity}</p>
    </section>
    ${r.quotes.length ? `<details class="rs-box rs-all"><summary>${Z("查看全部原话", "All quoted comments")} · ${r.quotes.length}</summary>
        <p class="rs-caption">${Z("编号仅在本篇有效，单条最多保留 300 字。", "References belong to this post only. Up to 300 characters per comment.")}</p>
        ${render(r.quotes.map(q => q.ref), quotes, reportIndex)}</details>` : ""}
  </article>`;
}

export const flattenReports = result => result.results.flatMap(group => group.reports);

function scope(result) {
  const origin = result.source === "example" ? Z("使用虚构示例。", "Fictional example. ") : result.source === "imported" ? Z("使用自行导入的摘要。", "Based on imported digests. ") :
    Z("各站按搜索顺序取样。", "Sampled in search order. ");
  return origin + Z("仅统计有提问主评的作品及平台，反对意见另列。不同作品不合并账号数，不比较点赞高低。",
    "Post and site counts use top-level requests. Counterpoints are shown separately. Accounts and likes are not combined across posts.");
}

function groupProblem(g) {
  const errors = new Set([g.error, ...(g.failures || []).map(f => f.code)].filter(Boolean));
  if (errors.size) return [...errors].map(problem).join(" ");
  if (!g.reports.length) return Z("搜索没有返回作品", "No search results");
  if (!g.reports.some(r => r.stats.top_level_with_text)) return Z("未读到文字主评", "No top-level text");
  return "";
}

export function topicsHTML(result, render = evidence) {
  const reports = flattenReports(result);
  const indices = reports.map(r => new Map(r.quotes.map(q => [q.ref, q])));
  const lookup = (pid, post) => reports.findIndex(r => r.platform === pid && r.post.id === post);
  const shared = result.themes.filter(t => t.platforms.length > 1);
  return `<section class="rs-box">
    <div class="rs-line"><h2>${esc(result.keyword)}</h2><span class="sp"></span>${reports.length ? tools("topics", 0) : ""}</div>
    <p class="rs-caption">${scope(result)}</p>
    <div class="rs-sites">${result.results.map(g => {
      const roots = g.reports.reduce((n, r) => n + r.stats.top_level_with_text, 0);
      const explanation = groupProblem(g);
      const limited = g.reports.filter(r => r.limited).length;
      return `<div>${platformName(g.platform)}<strong>${g.reports.length} ${Z("篇作品", g.reports.length === 1 ? "post" : "posts")} · ${roots} ${Z("条主评", "top-level")}</strong>
        ${limited ? `<small class="rs-counter">${Z(`${limited} 篇样本有限`, `Limited sample in ${limited}`)}</small>` : ""}
        ${explanation ? `<small class="rs-counter">${esc(explanation)}</small>` : ""}</div>`;
    }).join("")}</div>
  </section>
  ${reports.length ? `<section class="rs-box"><div class="rs-line"><h2>${Z("话题线索", "Topic signals")}</h2>
    <span class="rs-caption">${Z(`${shared.length} 个话题在多个平台出现`, `${shared.length} themes across multiple sites`)}</span></div>
    <p class="rs-caption">${Z("只描述本次样本。展开核对每篇的提问与反例，不能据此推断全平台趋势。", "Review requests and counterpoints in each sample. These are not platform-wide trends.")}</p>
    ${result.themes.map((t, i) => `<details class="rs-theme rs-topic" ${i === 0 ? "open" : ""}>
      <summary><span class="rs-theme-name">${esc(name(t))}</span><span class="rs-counts">${t.platforms.length} ${Z("个平台", "sites")} · ${t.posts} ${Z("篇作品", "posts")} · ${t.roots} ${Z("条主评", "roots")}</span></summary>
      <div class="rs-evidence">${t.sources.map(src => {
        const index = lookup(src.platform, src.post_id), r = reports[index];
        if (!r) return "";
        const quotes = indices[index];
        return `<div class="rs-source"><h4>${platformName(src.platform)}${esc(title(r))} ${sourceLink(r.post.url)}
            ${r.limited ? `<span class="rs-pill rs-debate">${Z("样本有限", "Limited sample")}</span>` : ""}</h4>
          ${render(src.support, quotes, index)}
          ${src.opposition.length ? `<h4 class="rs-counter">${Z("不同意见", "Counterpoints")}</h4>${render(src.opposition, quotes, index)}` : ""}</div>`;
      }).join("")}</div></details>`).join("") || `<p>${Z("没有识别出具体需求。请核对各篇报告的采集范围。", "No requests identified. Check the sampling notes below.")}</p>`}
  </section>
  <h2>${Z("逐篇核查", "Review individual posts")}</h2>
  ${reports.map((r, i) => `<details class="rs-box rs-all"><summary>${platformName(r.platform)} ${esc(title(r))} · ${fmtN(r.stats.top_level_with_text)} ${Z("条主评", "text roots")}${r.limited ? Z(" · 样本有限", " · Limited") : ""}</summary>
    ${reportHTML(r, i, render)}</details>`).join("")}` : ""}`;
}

// Plain, portable Markdown. Site text is quoted rather than interpreted as markup.
const md = s => String(s ?? "").replace(/\s+/g, " ").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/([\\\x60*_[\]])/g, "\\$1");
export function reportText(r) {
  const stats = r.stats;
  const rows = [`# ${md(title(r))}`,
    [pname(r.platform), r.post.id, /^https?:\/\//i.test(r.post.url) ? r.post.url : ""].filter(Boolean).map(md).join(" · "),
    Z(`本次 ${stats.fetched} 条，文字主评 ${stats.top_level_with_text} 条、回复 ${stats.replies} 条、主评可区分账号 ${stats.top_level_accounts} 个。`,
      `${stats.fetched} records, ${stats.top_level_with_text} text roots, ${stats.replies} replies, ${stats.top_level_accounts} known accounts.`),
    r.stats.reported_total == null ? Z("平台总数未知", "Reported total unknown") : Z(`平台显示总数 ${r.stats.reported_total}`, `Reported total ${r.stats.reported_total}`),
    r.stats.top_level_without_author_ref ? Z(`${stats.top_level_without_author_ref} 条主评账号未知`, `${stats.top_level_without_author_ref} top-level authors unknown`) : "",
    collectSummary(r.collect) || Z("未记录停止原因", "No stop reason recorded"), r.collect.error ? problem(r.collect.error) : "", r.post_error ? problem(r.post_error) : "", note(r), clarity];
  for (const t of r.themes) {
    rows.push(`## ${md(name(t))} · ${actionLabel(t)}`, counts(t), md(draft(t)), md(actionText(t)));
    if (t.support.length) rows.push(Z("提问与需求 ", "Requests ") + t.support.join(", "));
    if (t.opposition.length) rows.push(Z("不同意见 ", "Counterpoints ") + t.opposition.join(", "));
  }
  rows.push("## " + Z("留言原话（每条最多 300 字）", "Quotes (up to 300 characters each)"));
  for (const q of r.quotes) rows.push(`> ${md(cite(q))} — ${md(q.text)}`);
  return rows.filter(Boolean).join("\n\n");
}

export function topicsText(data) {
  const parts = ["# " + md(data.keyword), scope(data)];
  for (const group of data.results) {
    const reason = groupProblem(group);
    if (reason) parts.push(md(pname(group.platform)) + " · " + md(reason));
  }
  for (const t of data.themes) {
    parts.push(`## ${md(name(t))} · ${t.platforms.map(pname).join(" / ")}`);
    for (const s of t.sources) {
      parts.push(`- ${md(pname(s.platform))} / ${md(s.post_id)} · ${Z("提问", "Requests")} ${s.support.join(", ") || "–"} · ${Z("不同意见", "Counterpoints")} ${s.opposition.join(", ") || "–"}`);
    }
  }
  return parts.concat(flattenReports(data).map(reportText)).join("\n\n");
}
