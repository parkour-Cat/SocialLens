import { $ } from "./core.js";
import { Z } from "./i18n.js";
import { showAnalysis } from "./analysis.js";
import { showLibrary } from "./library.js";
import { icon } from "./research-common.js";
import { showTracking } from "./tracking.js";

const tabs = {
  report: Z("评论分析", "Reports"),
  tracking: Z("账号追踪", "Tracking"),
  topics: Z("选题研究", "Topics"),
  library: Z("知识库", "Library"),
};

export function showResearch(params) {
  const tab = Object.hasOwn(tabs, params.get("tab")) ? params.get("tab") : "report";
  $("main").innerHTML = `<div class="wrap rs" translate="no">
    <header class="ph"><div><div class="eyebrow">RESEARCH</div><h1>${Z("创作研究", "Research")}</h1></div>
      <div class="stats">${Z("本地规则分析 · 无需模型密钥", "Local analysis · No AI key needed")}</div></header>
    <nav class="rs-tabs" aria-label="${Z("创作研究", "Research")}">${Object.entries(tabs).map(([id, name]) =>
      `<a href="#/research?tab=${id}" ${id === tab ? 'aria-current="page"' : ""}>${icon(id)}${name}</a>`).join("")}</nav>
    <section id="rs-content" class="rs-stack"></section>
  </div>`;
  const root = $("rs-content");
  if (tab === "library") showLibrary(root);
  else if (tab === "tracking") showTracking(root);
  else showAnalysis(root, tab);
}
