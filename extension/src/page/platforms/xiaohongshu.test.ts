import { afterEach, expect, it, vi } from "vitest";

import type { PageActionContext } from "./types";
import { xiaohongshuPage } from "./xiaohongshu";

const search = xiaohongshuPage.actions.search_posts;
const idA = "a".repeat(24);
const idB = "b".repeat(24);
const idC = "c".repeat(24);

function ctxFor(value: unknown) {
  const get = vi.fn(async () => value);
  return { waitCapture: get, scrollCapture: get } as unknown as PageActionContext;
}

function card(id: string, text: string) {
  return {
    querySelector: (selector: string) => {
      if (selector === 'a[href*="/search_result/"]') return { pathname: "/search_result/" + id };
      if (selector === ".name-time-wrapper .time") return { textContent: text };
      return null;
    },
  };
}

afterEach(() => {
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("does not access the DOM or wait when dates are already in the API", async () => {
  vi.useFakeTimers();
  const items = [
    { id: idA, note_card: { time: 1797151651473 } },
    { id: idB, note_card: { corner_tag_info: [{ type: "publish_time", text: "11-25" }] } },
    { id: idC, model_type: "suggestion" },
  ];
  const capture = { body: { data: { items } } };
  expect(await search({}, ctxFor(capture))).toBe(capture);
});

it.each([false, true])("adds labels by ID from delayed and reordered results (more=%s)", async more => {
  vi.useFakeTimers();
  const items = [{ id: idA }, { id: idB }, { id: idC, note_card: { time: 1797151651 } }];
  const capture = { body: { data: { items } } };
  const query = vi.fn().mockReturnValueOnce([]).mockReturnValue([
    card(idC, "01-02"), card(idB, " 2天前 "), card("d".repeat(24), "01-03"), card(idA, "2025-12-21"),
  ]);
  vi.stubGlobal("document", { querySelectorAll: query });
  const ctx = ctxFor(capture);
  const result = search({ more }, ctx);
  await vi.advanceTimersByTimeAsync(500);
  expect(await result).toEqual({ ...capture, _date_labels: { [idA]: "2025-12-21", [idB]: "2天前" } });
  expect(capture).not.toHaveProperty("_date_labels");
  expect(ctx.waitCapture).toHaveBeenCalledTimes(1);
});

it("leaves unmatched notes undated when the page layout changes", async () => {
  vi.useFakeTimers();
  const capture = { body: { data: { items: [{ id: idA }] } } };
  vi.stubGlobal("document", { querySelectorAll: () => [card(idB, "02-18")] });
  const result = search({ more: true }, ctxFor(capture));
  await vi.advanceTimersByTimeAsync(500);
  expect(await result).toBe(capture);
});
