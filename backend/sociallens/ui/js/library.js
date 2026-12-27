// Deliberate, editable saves. Only whitelisted text fields leave the preview.
import { api, esc, toast, on, saveBlob, S, pname } from "./core.js";
import { Z } from "./i18n.js";
import { getList, titleOf } from "./results.js";
import { dateLabel, dialog, handleForm, icon, platformName, problem, send, sourceLink, tagsOf } from "./research-common.js";

const kinds = {
  post: Z("帖子", "Post"), comment: Z("评论", "Comment"), transcript: Z("字幕", "Transcript"),
  report: Z("分析报告", "Report"), note: Z("笔记", "Note"),
};

function publicURL(value) {
  try {
    const u = new URL(value);
    if (!["https:", "http:"].includes(u.protocol) || u.username || u.password) return null;
    const id = u.searchParams.get("v");
    u.search = ""; u.hash = "";
    if (/(^|\.)youtube\.com$/i.test(u.hostname) && u.pathname === "/watch" && id) u.searchParams.set("v", id);
    return u.href;
  } catch { return null; }
}

export function saveDialog(entry = { kind: "note" }) {
  const editing = !!entry.id;
  const large = entry.content?.length > 50000;
  const preview = large ? entry.content.slice(0, 5000) : entry.content;
  const url = publicURL(entry.url);
  const label = editing ? Z("编辑收藏", "Edit saved item") : Z("保存到知识库", "Save to library");
  const box = dialog(label, `<form class="rs-stack">
    <div class="rs-line rs-caption"><span class="rs-pill">${kinds[entry.kind]}</span>${platformName(entry.platform)}
      ${sourceLink(url)}${entry.post_id ? `<span class="mono">${esc(entry.post_id)}</span>` : ""}</div>
    <label>${Z("标题", "Title")}<input class="field" required maxlength="250" name="title" value="${esc(entry.title?.slice(0, 250))}"></label>
    <label>${Z("正文预览", "Preview text")}<textarea class="field" rows="9" name="content" required maxlength="5000000" ${large ? "readonly" : ""}>${esc(preview)}</textarea></label>
    ${large ? `<div class="rs-line rs-caption">${Z("仅预览开头，保存时包含全文。", "Previewing the start. The entire text will be saved.")}
      <button type="button" class="btn sm" data-edit-all>${Z("展开全文编辑", "Edit full text")}</button></div>` : ""}
    <label>${Z("标签", "Tags")}<input class="field" name="tags" value="${esc(entry.tags?.join(", "))}" placeholder="${Z("用逗号分隔，如 剪辑，教程", "Comma-separated, e.g. editing, tutorials")}"></label>
    <label>${Z("我的批注", "My notes")}<textarea class="field" rows="2" maxlength="8000" name="note">${esc(entry.note)}</textarea></label>
    <p class="rs-caption">${Z("仅保存在本机，AI 可按需检索。请检查文字里的个人信息。", "Stored locally. AI tools can retrieve saved text. Check for personal information.")}</p>
    <span role="alert"></span>
    <div class="rs-line">${editing ? `<button type="button" class="btn ghost rs-danger" data-remove>${Z("删除", "Delete")}</button>
      <button type="button" class="btn ghost" data-download>${icon("down")}${Z("导出文本", "Export text")}</button>` : ""}
      <span class="sp"></span><button type="button" class="btn" data-dismiss>${Z("取消", "Cancel")}</button>
      <button type="submit" class="btn primary">${Z("保存", "Save")}</button></div>
  </form>`);
  const editor = box.querySelector("[name=content]");
  if (large) box.querySelector("[data-edit-all]").onclick = e => {
    editor.value = entry.content;
    editor.readOnly = false;
    e.target.closest(".rs-line").remove();
    editor.focus();
  };
  const refresh = () => document.querySelector("#rs-library")?.dispatchEvent(new Event("reload"));
  if (editing) {
    box.querySelector("[data-remove]").onclick = async () => {
      if (!confirm(Z("确定从知识库删除这份收藏和批注吗？", "Delete this saved item and its notes?"))) return;
      try {
        await api("/library/" + entry.id, { method: "DELETE" });
        box.close(); refresh(); toast(Z("收藏已删除", "Removed"));
      } catch (e) { box.querySelector("[role=alert]").textContent = problem(e); }
    };
    box.querySelector("[data-download]").onclick = () =>
      saveBlob(`sociallens-${entry.id}.txt`, [entry.title, url, entry.content, entry.note].filter(Boolean).join("\n\n"), "text/plain;charset=utf-8");
  }
  handleForm(box, async data => {
    const tags = tagsOf(data.get("tags"));
    if (tags.length > 20 || tags.some(t => t.length > 40)) throw new Error(Z("最多 20 个标签，每个不超过 40 字。", "Up to 20 tags of 40 characters each."));
    const content = editor.readOnly ? entry.content : data.get("content");
    if (content.length > 5000000) throw new Error(Z("正文超过 500 万字，请导出完整报告后分篇保存。", "Over 5 million characters. Export the complete report and save individual posts."));
    const fields = { title: data.get("title"), content, note: data.get("note"), tags };
    const saved = editing ? await send("/library/" + entry.id, fields, "PATCH") : await send("/library", {
      kind: entry.kind, platform: entry.platform || "", post_id: entry.post_id || "",
      source_id: entry.source_id || "", url, ...fields,
    });
    box.close();
    refresh();
    toast(saved.created === false ? Z("已收藏过，保留了原有笔记。", "Already saved. Existing notes kept.") : Z("已保存到知识库", "Saved to library"));
  });
}

export function saveItem(it, kind, pid) {
  if (!it) return;
  if (kind === "comments") {
    if (!it.content?.trim()) return toast(Z("这条评论没有文字", "This comment has no text"), true);
    return saveDialog({
      kind: "comment", platform: pid, post_id: String(it.post_id || ""), source_id: String(it.id || ""),
      title: it.content.slice(0, 56), content: it.content, url: it.url,
    });
  }
  saveDialog({ kind: "post", platform: pid, post_id: String(it.id), url: it.url,
    title: titleOf(it), content: it.content || it.title || it.url || String(it.id) });
}

on("rsSaveComment", (lid, index, pid) => saveItem(getList(lid)?.[index], "comments", pid));
on("rsSaveItem", saveItem);

on("rsTranscript", async (it, pid, button) => {
  const old = button.innerHTML;
  button.disabled = true;
  button.textContent = Z("读取字幕…", "Loading…");
  try {
    const transcript = (await api(`/${encodeURIComponent(pid)}/posts/${encodeURIComponent(it.id)}/transcript`)).data;
    if (!transcript?.text?.trim()) return toast(Z("暂无可读字幕", "No transcript available"), true);
    saveDialog({ kind: "transcript", platform: pid, post_id: String(it.id), url: it.url,
      title: [Z("字幕", "Transcript"), transcript.language, titleOf(it)].filter(Boolean).join(" · "),
      content: transcript.text });
  } catch (e) { toast(problem(e), true); }
  finally { button.disabled = false; button.innerHTML = old; }
});

function row(item) {
  const tags = item.tags.map(t => `<button class="rs-tag" type="button" data-tag="${esc(t)}">#${esc(t)}</button>`).join("");
  return `<article class="rs-box rs-library-row">
    <div class="rs-line rs-caption"><span class="rs-pill">${kinds[item.kind]}</span>${platformName(item.platform)}
      <span class="sp"></span>${dateLabel(item.updated_at)}</div>
    <button class="rs-item-title" data-item="${item.id}">${esc(item.title)}</button>
    <p class="rs-snippet">${esc(item.snippet)}</p>
    ${item.note ? `<p class="rs-annotation">${esc(item.note)}</p>` : ""}
    <div class="rs-line">${tags}<span class="sp"></span>${sourceLink(item.url)}
      <button class="btn sm" data-item="${item.id}">${Z("查看与编辑", "View & edit")}</button></div>
  </article>`;
}

export function showLibrary(root) {
  const opts = Object.entries(kinds).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  const platforms = S.platforms.map(p => `<option value="${esc(p.id)}">${esc(pname(p.id))}</option>`).join("");
  root.innerHTML = `<form id="rs-library" class="rs-filters">
    <div class="rs-input">${icon("search")}<input type="search" name="q" aria-label="${Z("检索知识库", "Search library")}" maxlength="200" placeholder="${Z("搜索标题、正文、标签或批注", "Search titles, text, tags and notes")}"></div>
    <select class="field" aria-label="${Z("收藏类型", "Content type")}" name="kind"><option value="">${Z("全部类型", "All types")}</option>${opts}</select>
    <select class="field" aria-label="${Z("来源平台", "Source platform")}" name="platform"><option value="">${Z("全部平台", "All platforms")}</option>${platforms}</select>
    <button class="btn primary" type="button" data-add>${icon("plus")}${Z("新建笔记", "New note")}</button>
  </form><div id="rs-hits" class="rs-stack" aria-live="polite"></div>`;
  const form = root.querySelector("#rs-library"), hits = root.querySelector("#rs-hits");
  let timer, revision = 0, offset = 0, tag = "";
  async function load(reset = true) {
    if (reset) offset = 0;
    const gen = ++revision;
    const params = new URLSearchParams({ limit: "12", offset: String(offset) });
    for (const [k, v] of new FormData(form)) if (v.trim()) params.set(k, v.trim());
    if (tag) params.set("tag", tag);
    try {
      const data = (await api("/library?" + params)).data;
      if (gen !== revision || !form.isConnected) return;
      if (!data.items.length && offset) { offset = Math.max(0, offset - 12); return load(false); }
      hits.innerHTML = `<div class="rs-line rs-caption"><b>${data.total} ${Z("份收藏", "saved items")}</b>
        ${tag ? `<button data-tag="" class="rs-tag">#${esc(tag)} ×</button>` : ""}
        <span class="sp"></span>${Z("独立保存，清理普通缓存不会移除收藏", "Saved separately from the temporary cache")}</div>
        ${data.items.length ? `<div class="rs-grid">${data.items.map(row).join("")}</div>` :
          `<div class="rs-empty">${icon("library")}<h3>${params.size > 2 ? Z("没有匹配的收藏", "No matching saves") : Z("把值得复看的内容留在这里", "Keep useful sources here")}</h3><p>${Z("在帖子详情中收藏正文、评论或字幕，也可以保存分析报告和自己的结论。", "Save a post, comment, transcript or analysis, or add your own notes.")}</p></div>`}
        ${data.total > 12 ? `<div class="rs-line"><button class="btn" data-step="-12" ${offset ? "" : "disabled"}>${Z("上一页", "Previous")}</button>
        <span>${offset + 1}–${offset + data.items.length} / ${data.total}</span><button class="btn" data-step="12" ${offset + 12 < data.total ? "" : "disabled"}>${Z("下一页", "Next")}</button></div>` : ""}`;
    } catch (e) { if (gen === revision) hits.textContent = problem(e); }
  }
  form.addEventListener("reload", () => load(false));
  form.onsubmit = e => { e.preventDefault(); clearTimeout(timer); load(); };
  form.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 200); };
  form.querySelector("[data-add]").onclick = () => saveDialog();
  hits.onclick = async e => {
    const btn = e.target.closest("button");
    if (!btn) return;
    if (btn.hasAttribute("data-tag")) { tag = btn.dataset.tag; load(); }
    if (btn.dataset.step) { offset += Number(btn.dataset.step); load(false); }
    if (btn.dataset.item) {
      try { saveDialog((await api("/library/" + btn.dataset.item)).data); }
      catch (err) { toast(problem(err), true); }
    }
  };
  load();
}
