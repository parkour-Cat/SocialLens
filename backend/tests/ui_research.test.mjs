import assert from "node:assert/strict";
import test from "node:test";

globalThis.window = {};
globalThis.document = { addEventListener() {} };
globalThis.localStorage = { getItem: (name) => name === "sl_lang" ? "zh" : null };

const { reportHTML, reportText, topicsHTML, topicsText, quotePager } = await import("../sociallens/ui/js/report-view.js");
const { sharedLink } = await import("../sociallens/ui/js/research-common.js");
const report = {
  platform: "bilibili", post: { id: "demo", title: "<img src=1 onerror=alert(1)>", url: "javascript:example" },
  stats: { fetched: 3, top_level_with_text: 2, replies: 1, top_level_accounts: 2, top_level_without_author_ref: 0 },
  collect: { stopped_by: "no_more", count: 3, total: 99, pages: 1, count_comparison: "below_reported" },
  limited: true, limitations: ["small_sample"],
  themes: [{ label: "字幕", support: ["T1", "T2"], opposition: ["O1"], accounts: 1, roots: 1, action: "verify" }],
  quotes: [
    { ref: "T1", text: "<script>test</script>字幕怎么导出？", likes: 0, author_ref: "A1" },
    { ref: "T2", text: "我也需要字幕", likes: 7, parent_ref: "T1", reply: true },
    { ref: "O1", text: "不需要字幕", likes: null, author_ref: "A2" },
  ],
};

test("reports render user text as text and distinguish zero likes from missing likes", () => {
  const html = reportHTML(report);
  assert.doesNotMatch(html, /<script>|<img src=1|href="javascript:/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /样本有限/);
  assert.match(html, /0 赞/);
  assert.match(html, /赞数未知/);
  assert.match(html, /平台显示 99 条/);
  assert.match(html, /不需要字幕/);
});

test("saved analysis links the supporting request and contrary evidence to their refs", () => {
  const text = reportText(report);
  assert.match(text, /T1/);
  assert.match(text, /O1/);
  assert.match(text, /不需要字幕/);
  assert.match(text, /样本有限/);
  assert.doesNotMatch(text, /<script>|javascript:/);
});

test("topic report surfaces incomplete sites and links quotes to the right post", () => {
  const html = topicsHTML({ keyword: "剪辑", results: [
    { platform: "bilibili", reports: [report], failures: [] },
    { platform: "youtube", error: "not_logged_in", reports: [], failures: [] },
  ], themes: [{ label: "字幕", sources: [{ platform: "bilibili", post_id: "demo", roots: 1, support: ["T1"], opposition: ["O1"] }],
                posts: 1, roots: 1, platforms: ["bilibili"] }] });
  assert.match(html, /需要登录/);
  assert.match(html, /不需要字幕/);
  assert.match(html, /bilibili/);
  assert.doesNotMatch(html, /<script>|href="javascript:/);
});

test("a draft topic is labeled as a suggestion and never used for a limited sample", () => {
  const candidate = { ...report, limited: false, limitations: [],
    themes: [{ ...report.themes[0], label: "字幕导出", action: "candidate", accounts: 2, roots: 2 }] };
  for (const render of [reportHTML, reportText]) {
    assert.match(render(candidate), /选题草稿.*字幕/);
    assert.match(render(candidate), /T1/);
    assert.doesNotMatch(render(report), /选题草稿/);
  }
});

test("imported and interrupted samples do not claim to be live search results", () => {
  const data = { keyword: "课堂", source: "imported", results: [
    { platform: "bilibili", reports: [report], failures: [] },
    { platform: "youtube", reports: [], failures: [{ post_id: "v1", code: "not_found" }] },
  ], themes: [] };
  for (const render of [topicsHTML, topicsText]) {
    assert.match(render(data), /导入/);
    assert.doesNotMatch(render(data), /按搜索顺序/);
    assert.match(render(data), /没有找到内容/);
    assert.match(render(data), /样本有限/);
  }
});

test("large reports render a bounded preview, keep every quote and expand in place", () => {
  const quotes = Array.from({ length: 200 }, (_, i) => ({ ...report.quotes[0], ref: "T" + (i + 1), text: "示例原话-" + i }));
  const long = { ...report, quotes, themes: [{ ...report.themes[0], support: quotes.map(q => q.ref), opposition: [] }] };
  const pager = quotePager();
  let html = reportHTML(long, 7, pager.show);
  assert.ok((html.match(/class="rs-quote"/g) || []).length < 100);
  assert.doesNotMatch(html, /示例原话-199/);
  assert.match(reportText(long), /示例原话-199/);
  const key = html.match(/data-more-quotes="(\d+)"/)[1];
  for (let i = 0; i < 20 && !html.includes("示例原话-199"); i++) html += pager.next(key);
  assert.match(html, /示例原话-199/);
  assert.match(html, /data-report="7"/);
  assert.equal(pager.next(key), "");
});

test("pasted share text keeps the address and drops unrelated text", () => {
  assert.equal(sharedLink("  BV1example01 ", true), "BV1example01");
  assert.equal(sharedLink("这篇笔记 https://xhslink.com/a/abc?xsec_token=demo&foo=1，复制打开"), "https://xhslink.com/a/abc?xsec_token=demo&foo=1");
  assert.equal(sharedLink("https://youtu.be/demo），快来看看"), "https://youtu.be/demo");
  assert.equal(sharedLink("space.bilibili.com/123"), "https://space.bilibili.com/123");
  assert.throws(() => sharedLink("BV1example01"));
  assert.throws(() => sharedLink("javascript:alert(1)", true));
});
