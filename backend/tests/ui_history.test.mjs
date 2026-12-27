// The console consists of native ES modules, independent of the extension build.
import assert from "node:assert/strict";
import test from "node:test";

globalThis.window = {};
globalThis.document = { addEventListener() {} };
globalThis.localStorage = { getItem: (name) => name === "sl_lang" ? "zh" : null };
const { collectSummary, exportRow } = await import("../sociallens/ui/js/core.js");
const { renderList } = await import("../sociallens/ui/js/results.js");

const post = { id: "sample", platform: "x", type: "video", metrics: { likes: 99, comments: 98 } };

test("history uses the response counts without mutating the current item", () => {
  const row = { ...post, metrics_then: { likes: 1 } };
  const table = renderList([row], "posts", "x", "table");
  assert.match(table, /class="r num">1<\/td>/);
  assert.doesNotMatch(table, /class="r num">9[89]<\/td>/);
  assert.match(renderList([row], "posts", "x", "card"), /♥ 1</);
  assert.match(renderList([post], "posts", "x", "card"), /♥ 99</);
  assert.equal(row.metrics.likes, 99);
});

test("CSV and Excel share historical fields, preserving unknowns and zeroes", () => {
  assert.equal(exportRow(post).likes, 99);
  assert.equal(exportRow({ ...post, metrics_then: null }).likes, undefined);
  assert.equal(exportRow({ ...post, metrics_then: { likes: 1 } }).likes, 1);
  const user = { id: "u", metrics: { followers: 50 }, metrics_then: { followers: 0 } };
  assert.equal(exportRow(user).followers, 0);
  const comment = { id: "c", post_id: "p", likes: 9, metrics_then: { likes: 0 } };
  assert.equal(exportRow(comment).likes, 0);
  assert.equal(exportRow({ ...comment, metrics_then: null }).likes, null);
});

test("the end of pagination alone never claims full coverage, including old tasks", () => {
  const result = { stopped_by: "no_more", count: 8, complete: true };
  assert.match(collectSummary({ ...result, total: 381260 }), /本次 8 条，平台显示 381260 条/);
  assert.match(collectSummary(result), /总数未知/);
  assert.match(collectSummary({ ...result, count_comparison: "conflicting_totals" }), /总数不一致/);
});
