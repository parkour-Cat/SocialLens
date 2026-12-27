import { S, api, capsOf, esc, hashFor, on, pname, toast, xs } from "./core.js";
import { Z } from "./i18n.js";
import { dateLabel, dialog, handleForm, icon, platformName, problem, send, sharedLink, sourceLink } from "./research-common.js";

const intervals = {
  0: Z("仅手动", "Manual only"), 6: Z("每 6 小时", "Every 6 hours"), 12: Z("每 12 小时", "Every 12 hours"),
  24: Z("每天", "Daily"), 168: Z("每周", "Weekly"),
};
const metrics = {
  likes: Z("赞", "Likes"), views: Z("播放", "Views"), comments: Z("评论", "Comments"),
  shares: Z("分享", "Shares"), collects: Z("收藏", "Saves"),
};
const labels = {
  baseline: Z("首次记录", "Baseline"), new: Z("首次出现", "First seen"),
  changed: Z("有变化", "Changed"), unchanged: Z("未发现变化", "No changes detected"),
};
const refresh = () => document.querySelector("#rs-track")?.dispatchEvent(new Event("reload"));
const checking = new Set();

async function check(id) {
  if (checking.has(id)) return;
  checking.add(id);
  refresh();
  try {
    const run = await send(`/tracking/${id}/check`, {});
    toast(summary(run));
  } catch (err) { toast(problem(err), true); }
  finally { checking.delete(id); refresh(); }
}

function editAccount(account, user, pid) {
  const sites = S.platforms.filter(site => capsOf(site.id).has("get_user_posts"));
  const title = account ? Z("追踪设置", "Tracking settings") : Z("添加追踪账号", "Track account");
  const box = dialog(title, `<form class="rs-stack">
    ${account ? `<div class="rs-line">${platformName(account.platform)}<span class="mono">${esc(account.user_id)}</span></div>`
    : `<label>${Z("账号主页链接", "Profile URL")}
      <input class="field" name="url" type="text" maxlength="2048" placeholder="https://…" required></label>
      <label class="rs-switch"><input type="checkbox" name="manual" ${user ? "checked" : ""}>${Z("使用平台和账号 ID", "Use a platform and account ID")}</label>
      <div class="rs-account-fields">
      <label>${Z("平台", "Site")}<select class="field" name="platform" required>${sites.map(({ id }) => `<option value="${esc(id)}" ${pid === id ? "selected" : ""}>${esc(pname(id))}</option>`).join("")}</select></label>
      <label>${Z("账号 ID", "Account ID")}<input name="user_id" class="field" required maxlength="256" value="${esc(user?.id)}"></label></div>`}
    <label>${Z("备注名", "Label")}<input class="field" name="label" ${account ? "required" : ""} maxlength="100" value="${esc((account?.label || user?.nickname || user?.name || "").slice(0, 100))}"></label>
    <label>${Z("检查频率", "Check frequency")}<select name="interval" class="field">
      ${Object.entries(intervals).map(([k, v]) => `<option value="${k}" ${Number(k) === (account?.interval_hours || 0) ? "selected" : ""}>${v}</option>`).join("")}
    </select></label>
    <div class="rs-caption">${Z("仅检查作品列表第一页。定期检查需要本地服务和浏览器扩展保持运行。遇到登录、验证或限流提示会暂停，请处理后手动检查。", "First page only. Scheduled checks need the backend and extension online. After sign-in, verification or rate limiting, check manually to resume.")}</div>
    ${!account ? `<div class="rs-caption">${Z("小红书主页链接中的访问参数会保留在本地，移除追踪时一并删除。", "Access parameters for Xiaohongshu profiles are kept locally until tracking is removed.")}</div>` : ""}
    <span role="alert"></span>
    <div class="rs-line">${account ? `<button type="button" class="btn ghost rs-danger" data-remove>${Z("移除追踪", "Remove")}</button>` : ""}
    <span class="sp"></span><button type="button" class="btn" data-dismiss>${Z("取消", "Cancel")}</button>
    <button type="submit" class="btn primary">${account ? Z("保存", "Save") : Z("添加并首次检查", "Add & check")}</button></div>
    </form>`);
  if (account) {
    box.querySelector("[data-remove]").onclick = async () => {
      if (!confirm(Z("停止追踪并删除这个账号的检查记录吗？知识库里的收藏会保留。", "Stop tracking and delete this history? Library items will remain."))) return;
      try {
        await api("/tracking/" + account.id, { method: "DELETE" });
        box.close();
        refresh();
      } catch (err) { box.querySelector("[role=alert]").textContent = problem(err); }
    };
  } else {
    const form = box.querySelector("form"), fields = form.elements;
    const choose = () => {
      const manual = fields.manual.checked;
      fields.url.closest("label").hidden = fields.url.disabled = manual;
      form.querySelector(".rs-account-fields").hidden = fields.platform.disabled = fields.user_id.disabled = !manual;
    };
    fields.manual.onchange = choose;
    choose();
  }
  handleForm(box, async data => {
    const fields = { label: data.get("label").trim(), interval_hours: Number(data.get("interval")) };
    if (account) {
      if (fields.interval_hours === account.interval_hours) delete fields.interval_hours;
      await send("/tracking/" + account.id, fields, "PATCH");
      box.close();
      refresh();
      return;
    }
    const target = data.has("manual") ? { platform: data.get("platform"), user_id: data.get("user_id").trim() } : { url: sharedLink(data.get("url")) };
    if (target.platform === pid && target.user_id === String(user?.id) && xs(user)) target.xsec_token = xs(user);
    const saved = await send("/tracking", { ...target, ...fields });
    box.close();
    if (saved.created) {
      toast(Z("已添加，正在读取第一页。", "Added. Reading the first page."));
      await check(saved.id);
    } else { toast(Z("已在追踪列表中，保留原有设置。", "Already tracked. Settings kept.")); refresh(); }
  });
}
on("rsTrack", (user, pid) => editAccount(null, user, pid));

function summary(run) {
  if (!run) return Z("尚未检查", "Not checked yet");
  if (run.error) return problem(run.error);
  if (run.baseline) return Z(`首次记录 ${run.count} 篇作品`, `Baseline · ${run.count} posts`);
  if (!run.count) return Z("本次未读到作品", "No posts returned");
  return Z(`首次出现 ${run.new} 篇 · 数据变化 ${run.changed} 篇`, `${run.new} first seen · ${run.changed} changed`);
}

function postHTML(post, platform) {
  const values = Object.entries(post.metrics).map(([key, value]) => {
    const diff = post.delta[key];
    return `<span>${metrics[key]} ${value.toLocaleString()} ${diff ? `<b class="${diff > 0 ? "rs-up" : "rs-counter"}">${diff > 0 ? "+" : ""}${diff.toLocaleString()}</b>` : ""}</span>`;
  }).join("");
  return `<div class="rs-post"><div class="rs-line"><span class="rs-pill ${post.state === "new" ? "rs-good" : ""}">${labels[post.state]}</span>
    <b>${esc(post.title || post.id)}</b><span class="sp"></span><a class="rs-link" href="${esc(hashFor("post", null, [platform, post.id]))}">${Z("查看详情", "Details")}</a>${sourceLink(post.url)}</div>
    <div class="rs-line rs-caption">${values || Z("本次没有可比较的数据", "No metrics available")}
    ${post.previous_at && post.state === "changed" ? `<span>${Z("对比", "Compared with")} ${dateLabel(post.previous_at)}</span>` : ""}</div></div>`;
}

function runHTML(run, i, platform) {
  const order = ["new", "changed", "baseline", "unchanged"];
  return `<details class="rs-run" ${i ? "" : "open"}>
    <summary>${dateLabel(run.checked_at)}　${esc(summary(run))}</summary>
    ${run.has_more ? `<p class="rs-caption">${Z("还有未读取的作品", "More posts were available")}</p>` : ""}
    ${[...run.items].sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state)).map(post => postHTML(post, platform)).join("")}</details>`;
}

function card(a) {
  const busy = a.running || checking.has(a.id);
  return `<article class="rs-box rs-stack" data-track="${a.id}">
    <div class="rs-line">${platformName(a.platform)}<h3>${esc(a.label)}</h3>${sourceLink(a.url, Z("主页", "Profile"))}
      <span class="sp"></span><button class="btn sm ghost" data-config>${icon("settings")}${Z("设置", "Settings")}</button>
      <button class="btn sm" data-check ${busy ? "disabled" : ""}>${busy ? `<span class="spin"></span>${Z("检查中", "Checking")}` : icon("refresh") + Z("立即检查", "Check now")}</button></div>
    <div class="rs-line rs-caption"><span class="rs-pill">${intervals[a.interval_hours]}</span>
      <span>${Z("上次检查", "Last check")} ${dateLabel(a.last_checked)}</span>
      ${a.next_check ? `<span>${Z("计划检查", "Next check")} ${dateLabel(a.next_check)}</span>` :
        a.interval_hours ? `<span class="rs-counter">${Z("已暂停，处理后请手动检查", "Paused. Check manually to resume.")}</span>` : ""}</div>
    <div class="rs-line"><b class="${a.last_error ? "rs-counter" : ""}">${esc(summary(a.last_run))}</b>
      <span class="sp"></span>${a.last_run ? `<button class="rs-link" data-history aria-expanded="false">${Z("检查记录", "Check history")}</button>` : ""}</div>
    <div data-runs hidden></div>
  </article>`;
}

export function showTracking(root) {
  root.innerHTML = `<div class="rs-line"><h2>${Z("竞品账号追踪", "Tracked accounts")}</h2><span class="sp"></span>
    <button class="btn ghost" data-refresh>${icon("refresh")}${Z("刷新列表", "Refresh")}</button>
    <button class="btn primary" data-add>${icon("plus")}${Z("添加账号", "Add account")}</button></div>
    <p class="rs-caption">${Z("首次读到的作品作为对比起点。以后只检查第一页，首次出现的作品可能是旧作。仅对比两次都读到的数据，最多保留 30 次检查记录。", "The first page sets a baseline. Newly seen posts may be older. Compare metrics available on both reads. History keeps 30 checks.")}</p>
    <div id="rs-track" class="rs-stack" aria-live="polite"></div>`;
  const list = root.querySelector("#rs-track");
  let accounts = [], generation = 0;
  async function load() {
    const current = ++generation;
    try {
      const data = (await api("/tracking")).data;
      if (current !== generation || !list.isConnected) return;
      accounts = data;
      list.innerHTML = data.map(card).join("") || `<div class="rs-empty">${icon("tracking")}
        <h3>${Z("从一个对标账号开始", "Start with one creator")}</h3>
        <p>${Z("粘贴账号主页，或在用户详情里点“追踪账号”。默认只在你手动检查时读取。", "Paste a profile URL or track an account from its details. Manual checks by default.")}</p></div>`;
    } catch (e) { if (current === generation) list.textContent = problem(e); }
  }
  root.querySelector("[data-add]").onclick = () => editAccount();
  root.querySelector("[data-refresh]").onclick = load;
  list.addEventListener("reload", load);
  list.onclick = async e => {
    const button = e.target.closest("button");
    if (!button) return;
    const row = button.closest("[data-track]"), account = accounts.find(a => a.id === Number(row.dataset.track));
    if (!account) return;
    if (button.hasAttribute("data-config")) editAccount(account);
    if (button.hasAttribute("data-check")) check(account.id);
    if (button.hasAttribute("data-history")) {
      const body = row.querySelector("[data-runs]");
      body.hidden = !body.hidden;
      button.setAttribute("aria-expanded", String(!body.hidden));
      if (body.hidden) return;
      body.innerHTML = '<span class="spin"></span>';
      try {
        const { runs } = (await api("/tracking/" + account.id)).data;
        body.innerHTML = runs.map((run, i) => runHTML(run, i, account.platform)).join("");
      } catch (err) { body.textContent = problem(err); }
    }
  };
  load();
}
