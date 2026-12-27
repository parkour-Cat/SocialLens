import { afterEach, expect, it, vi } from "vitest";

import { bilibiliPage } from "./bilibili";
import type { PageActionContext } from "./types";

afterEach(() => vi.unstubAllGlobals());

const manual = { lan: "zh-CN", ai_type: 0, subtitle_url: "//example.invalid/manual" };
const automatic = { lan: "ai-zh", ai_type: 1, subtitle_url: "//example.invalid/auto" };

function context(tracks: typeof manual[]): PageActionContext {
  vi.stubGlobal("document", { cookie: "buvid3=demo", readyState: "complete" });
  const fetch: PageActionContext["fetch"] = async (input, options) => {
    const url = new URL(String(input));
    if (url.hostname === "example.invalid") {
      expect(options?.credentials).not.toBe("include");
      return Response.json({ body: [{ from: 0, to: 1, content: url.pathname }] });
    }
    switch (url.pathname) {
      case "/x/web-interface/nav":
        return Response.json({ code: 0, data: { wbi_img: {
          img_url: "https://example.invalid/" + "a".repeat(32) + ".png",
          sub_url: "https://example.invalid/" + "b".repeat(32) + ".png",
        } } });
      case "/x/web-interface/wbi/view":
        return Response.json({ code: 0, data: { aid: 100, cid: 200 } });
      case "/x/player/wbi/v2":
        return Response.json({ code: 0, data: { subtitle: { subtitles: tracks } } });
      default:
        throw new Error("Unexpected request in offline transcript test");
    }
  };
  return { fetch } as PageActionContext;
}

it("registers the Bilibili transcript action and prefers manual subtitles", async () => {
  const result = await bilibiliPage.actions.get_transcript({ id: "BVdemo" }, context([automatic, manual]));
  expect(result).toMatchObject({ post_id: "BVdemo", cid: 200, track: manual, body: [{ content: "/manual" }] });
});

it("can request a specific track and reports missing subtitles", async () => {
  const get = bilibiliPage.actions.get_transcript;
  const result = await get({ id: "100", cid: 200, lang: "ai-zh" }, context([manual, automatic]));
  expect(result).toMatchObject({ track: automatic, body: [{ content: "/auto" }] });
  await expect(get({ id: "100", cid: 200 }, context([]))).rejects.toMatchObject({ code: "not_found" });
});
