import assert from "node:assert/strict";
import test from "node:test";

globalThis.window = {};
globalThis.document = { addEventListener() {} };
globalThis.localStorage = { getItem: name => name === "sl_lang" ? "zh" : null };
globalThis.ICONS = {};
const { filterChecks, renderRows, resultsHTML, connectionHTML, exportChecks } = await import("../sociallens/ui/js/checks-view.js");

const rows = [
  { platform: "bilibili", action: "get_comments", stage: "first", state: "ok", items: 2, readable: 1, checked_at: "2026-04-02T00:00:00Z", version: "0.3.0" },
  { platform: "bilibili", action: "get_comments", stage: "next", state: "unverified", items: 2, readable: 1, new_items: 0, code: "no_new_items", last_ok_at: "2026-04-01T00:00:00Z", last_ok_version: "0.2.0" },
  { platform: "bilibili", action: "get_feed", stage: "first", state: "previous_version", version: "0.2.0" },
  { platform: "youtube", action: "get_post", stage: "single", state: "blocked", code: "captcha_required", url: "https://example.invalid/secret" },
  { platform: "youtube", action: "get_comments", stage: "next", state: "skipped", code: "no_next_page" },
];

test("action filter preserves the exact stage and export drops input", () => {
  assert.deepEqual(filterChecks(rows, "bilibili", "core", "all"), rows.slice(0, 2));
  assert.deepEqual(filterChecks(rows, "", "all", "blocked"), [rows[3]]);
  assert.deepEqual(filterChecks(rows, "youtube", "get_comments", "all"), [rows[4]]);
  const data = JSON.parse(exportChecks(rows));
  assert.equal(data[1].new_items, 0);
  assert.equal(data[1].last_ok_version, "0.2.0");
  assert.equal(data[3].url, undefined);
});

test("check rows show evidence and avoid implying that a skipped step worked", () => {
  const html = renderRows(rows);
  for (const label of ["评论", "新记录", "0.2.0", "验证码", "没有下一页", "旧版", "已跳过"]) assert.ok(html.includes(label), label);
  assert.match(resultsHTML({platform: "bilibili", checks: rows.slice(0, 2)}), /1\s*\/\s*2/);
  assert.doesNotMatch(renderRows([{...rows[0], action: "<b>test</b>", version: "<svg onload=alert()>"}]), /<b>test|<svg onload/);
});

test("installation separates offline, connected and version warning states", () => {
  assert.match(connectionHTML(null), /无法连接/);
  assert.match(connectionHTML({backend_version: "1", extension: {online: false}}), /等待连接/);
  const online = {backend_version: "1", extension: {online: true, extension_version: "1", warnings: []}};
  assert.match(connectionHTML(online), /已连接/);
  online.extension.warnings = [{code: "missing_actions"}];
  assert.match(connectionHTML(online), /需要检查/);
});
