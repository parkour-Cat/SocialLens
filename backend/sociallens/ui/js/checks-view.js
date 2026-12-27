// Pure views shared by the live check, the local history and its file export.
import { esc, logo, pname } from "./core.js";
import { Z } from "./i18n.js";

export const names = {
  get_post: Z("作品详情", "Post details"), get_comments: Z("评论", "Comments"), get_replies: Z("楼中楼", "Replies"),
  search_posts: Z("搜索作品", "Post search"), search_users: Z("搜索账号", "Account search"),
  get_user: Z("账号详情", "Account details"), get_user_posts: Z("账号作品", "Account posts"),
  get_feed: Z("推荐流", "Feed"), get_trending: Z("热榜", "Trending"), get_transcript: Z("字幕", "Transcript"),
};
export const states = {
  ok: Z("已通过", "Passed"), blocked: Z("受阻", "Blocked"), failed: Z("失败", "Failed"),
  unverified: Z("未证实", "Inconclusive"), skipped: Z("已跳过", "Skipped"),
  untested: Z("未测", "Untested"), previous_version: Z("仅旧版", "Older version"),
};
const reasons = {
  extension_offline: Z("扩展未连接", "Extension offline"), not_logged_in: Z("请先登录", "Sign in first"),
  captcha_required: Z("需要完成验证码", "Complete the captcha"), rate_limited: Z("平台限流，请稍后再试", "Rate limited, wait before retrying"),
  timeout: Z("等待超时", "Timed out"), parse_error: Z("无法解析页面", "Could not parse the page"),
  unsupported: Z("尚未支持", "Unsupported"), not_found: Z("找不到作品", "Post not found"),
  cursor_expired: Z("翻页已失效，请重新读首页", "Restart from page one"),
  no_new_items: Z("未发现新记录", "No new records"), no_next_page: Z("没有下一页", "No next page"),
  no_baseline: Z("缺少前一页，无法比较", "No earlier page for comparison"),
  missing_ids: Z("缺少记录编号", "Missing record IDs"), invalid_result: Z("返回格式异常", "Unexpected response"),
  empty: Z("返回为空", "Empty result"), no_text: Z("没有有效文字", "No readable text"),
  no_data: Z("缺少有效内容", "No usable content"), extension_error: Z("扩展请求失败", "Extension request failed"),
  internal: Z("服务异常", "Server error"), bad_request: Z("请检查链接或参数", "Check the URL or parameters"),
};
const stage = { first: Z("首页", "First"), next: Z("翻页", "Next") };
const fields = ["platform", "action", "stage", "state", "previous_state", "code", "items", "readable", "new_items",
  "version", "checked_at", "last_ok_at", "last_ok_version"];

export function exportChecks(rows) {
  return JSON.stringify(rows.map(row => Object.fromEntries(fields.map(key => [key, row[key]]))), null, 2);
}
export function filterChecks(rows, platform, action, state) {
  return rows.filter(row => {
    if ((platform && row.platform !== platform) || (state !== "all" && row.state !== state)) return false;
    if (action === "core") return row.action === "get_post" || row.action === "get_comments" ||
      (row.action === "search_posts" && row.stage === "first");
    return action === "all" || row.action === action;
  });
}
const title = r => esc([names[r.action] || r.action, stage[r.stage]].filter(Boolean).join(" · "));
function badge(state) {
  const style = state === "ok" ? "ok" : state === "failed" ? "bad" : state === "blocked" ? "warn" : "quiet";
  return `<span class="ck-badge ${style}">${esc(states[state] || state)}</span>`;
}
function date(value, version) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(+date)) return "—";
  const two = v => String(v).padStart(2, "0");
  const label = `${date.getFullYear()}-${two(date.getMonth()+1)}-${two(date.getDate())} ${two(date.getHours())}:${two(date.getMinutes())}`;
  return `<time title="${esc(value)}" datetime="${esc(value)}">${label}</time>${version ? `<small>v${esc(version)}</small>` : ""}`;
}
const reason = row => row.code ? esc(reasons[row.code] || row.code) : "";
function samples(row) {
  if (row.items == null) return "—";
  const label = ["get_comments", "get_replies", "get_transcript"].includes(row.action) ? Z("有文字", "with text") : Z("有效", "usable");
  const newCount = row.stage === "next" && row.new_items != null ? ` · ${esc(row.new_items)} ${Z("条新记录", "new")}` : "";
  return `${esc(row.items)} ${Z("条", "records")}<small>${esc(row.readable)} ${label}${newCount}</small>`;
}
export function renderRows(rows) {
  if (!rows.length) return `<div class="ck-empty">${Z("没有符合筛选条件的记录。", "No checks match these filters.")}</div>`;
  const headings = [Z("平台", "Platform"), Z("功能", "Action"), Z("最近结果", "Latest result"), Z("返回样本", "Sample"),
    Z("检查时间", "Checked"), Z("上次成功", "Last success")];
  return `<table class="ck-table"><thead><tr>${headings.map(h => `<th scope="col">${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(row => `<tr>
      <td><span class="ck-platform">${logo(row.platform)}${esc(pname(row.platform))}</span></td>
      <td>${title(row)}</td><td>${badge(row.state)}${row.code ? `<small>${reason(row)}</small>` : ""}</td>
      <td data-label="${headings[3]}">${samples(row)}</td><td data-label="${headings[4]}">${date(row.checked_at, row.version)}</td>
      <td data-label="${headings[5]}">${date(row.last_ok_at, row.last_ok_version)}</td>
    </tr>`).join("")}</tbody></table>`;
}
export function resultsHTML({ platform, checks }) {
  const ok = checks.filter(row => row.state === "ok").length;
  return `<div class="ck-outcome"><strong>${esc(pname(platform))} · ${ok} / ${checks.length} ${Z("项通过", "passed")}</strong>
    <div>${checks.map(row => `<div><b>${title(row)}</b>${badge(row.state)}<span>${reason(row) || samples(row)}</span></div>`).join("")}</div></div>`;
}
export function connectionHTML(status) {
  if (!status) return `<span class="ck-badge bad">${Z("无法连接本机服务", "Server unavailable")}</span>`;
  const ext = status.extension;
  const warn = ext?.warnings?.length || (ext?.extension_version && ext.extension_version !== status.backend_version);
  const line = !ext?.online ? Z("等待连接", "Waiting for extension") : warn ? Z("需要检查", "Needs attention") : Z("已连接", "Connected");
  return `<span class="ck-badge ${ext?.online && !warn ? "ok" : "warn"}"><i></i>${line}</span>`;
}
