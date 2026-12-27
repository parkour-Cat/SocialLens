// Shared presentation for the creator pages. Keep site content out of executable markup.
import { api, esc, fmtT, logo, pname, toast } from "./core.js";
import { Z } from "./i18n.js";

const paths = {
  research: "M4 19V5m0 14h16M8 14l4-5 4 3 4-7M16 5h4v4",
  report: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h4",
  topics: "M3 7h18M3 17h18M8 3l-2 18M18 3l-2 18",
  tracking: "M5 19v-2a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v2M14 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0M18 7h4m-2-2v4",
  library: "M6 4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17l-6-4-6 4z",
  link: "M10 13a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-2 2M14 11a4 4 0 0 0-6 0l-4 4a4 4 0 0 0 6 6l2-2",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
  down: "M12 3v13m-5-5 5 5 5-5M4 16v4h16v-4",
  plus: "M12 5v14M5 12h14",
  play: "M7 4v16l13-8z",
  refresh: "M20 10a8 8 0 1 0-1 7M20 4v6h-6",
  close: "M6 6l12 12M6 18 18 6",
  external: "M14 4h6v6M20 4 10 14M10 5H4v15h15v-6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  settings: "M4 7h6m4 0h6M4 17h10m4 0h2M10 4v6m6 4v6",
  time: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2",
};
export const icon = (name) => `<svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
export function platformName(id) {
  return id && /^[a-z_]+$/.test(id) ? `<span class="rs-platform">${logo(id)}${esc(pname(id))}</span>` : "";
}
export const dateLabel = value => value ? esc(fmtT(value)) : "–";
export const tagsOf = str => [...new Set(str.split(/[,，、\n]+/).map(s => s.trim()).filter(Boolean))];
export const send = (path, body, method = "POST") => api(path, { method, body: JSON.stringify(body) }).then(r => r.data);
// Share sheets often copy a title and instructions around the actual URL.
export function sharedLink(value, allowVideoId = false) {
  const input = value.trim();
  if (allowVideoId && /^(?:BV[0-9a-zA-Z]{10}|av\d+)$/.test(input)) return input;
  const text = /^[\w.-]+\.[a-z]{2,}\//i.test(input) ? "https://" + input : input;
  const link = text.match(/https?:\/\/[^\s<>"'，。！？；【】（）…]+/i)?.[0].replace(/[).,;!\]]+$/, "");
  if (link) return link;
  throw new Error(allowVideoId ? Z("请粘贴作品链接或输入 BV 号。", "Paste a post link or a BV ID.") : Z("请粘贴账号主页链接。", "Paste a profile URL."));
}
export function sourceLink(url, label = Z("查看原作", "Open source")) {
  if (!url || !/^https?:\/\//i.test(url)) return "";
  return `<a class="rs-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ${icon("external")}</a>`;
}

const problems = {
  extension_offline: Z("扩展未连接，请先打开装有配套扩展的 Chrome。", "Open Chrome with the matching extension."),
  not_logged_in: Z("需要登录该平台，登录后再手动检查。", "Sign in to the platform, then check manually."),
  rate_limited: Z("平台限流，已停止本次读取。请等待冷却结束。", "Rate limited. Wait for the cooldown."),
  captcha_required: Z("平台需要验证。请在浏览器处理验证后再手动检查。", "Complete verification in your browser before retrying."),
  unsupported: Z("这个平台暂不支持该操作。", "This action is unavailable on this platform."),
  not_found: Z("没有找到内容，可能已不可见。", "This content is unavailable."),
  timeout: Z("读取超时，可在任务页核对已读到的内容。", "Timed out. Check Tasks for any partial results."),
  parse_error: Z("平台返回的内容无法解析。", "The platform response could not be read."),
  internal: Z("本次读取失败，请在任务页查看详情。", "Read failed. Check Tasks for details."),
  cancelled: Z("任务已取消。", "Cancelled."),
};
export function problem(err) {
  const code = err?.code || err;
  if (Object.hasOwn(problems, code)) return problems[code];
  if (code === "bad_request" || code === 422) return Z("请检查链接、账号、摘要格式或采样范围。", "Check the link, account, digest format or sample bounds.");
  return err?.message || String(code || Z("操作失败", "Operation failed"));
}

export function dialog(title, content) {
  const node = document.createElement("dialog");
  node.className = "rs-dialog";
  node.setAttribute("aria-label", title);
  node.setAttribute("translate", "no");
  node.innerHTML = `<div class="rs-line"><h2>${esc(title)}</h2><button type="button" class="btn ghost sm" aria-label="${Z("关闭", "Close")}" data-dismiss>${icon("close")}</button></div>${content}`;
  node.querySelectorAll("[data-dismiss]").forEach(el => el.onclick = () => node.close());
  node.addEventListener("close", () => node.remove(), { once: true });
  document.body.append(node);
  node.showModal();
  return node;
}

export function handleForm(node, submit) {
  const form = node.querySelector("form");
  form.onsubmit = async e => {
    e.preventDefault();
    const button = form.querySelector("button[type=submit]");
    if (button.disabled) return;
    const fields = new FormData(form);
    const error = form.querySelector("[role=alert]");
    error.textContent = "";
    button.disabled = true;
    try {
      await submit(fields);
    } catch (err) {
      if (node.isConnected) error.textContent = problem(err);
      else toast(problem(err), true);
    } finally { button.disabled = false; }
  };
}
