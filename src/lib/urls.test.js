import { describe, expect, test } from "vitest";
import { classifyUrl, parseUrlList } from "./urls";

const VID = "dQw4w9WgXcQ";

describe("classifyUrl", () => {
  test.each([
    `https://www.youtube.com/watch?v=${VID}`,
    `https://youtu.be/${VID}?si=x`,
    `https://youtube.com/shorts/${VID}`,
    `https://m.youtube.com/live/${VID}`,
  ])("youtube %s", (url) => {
    expect(classifyUrl(url)).toEqual({ platform: "youtube", videoId: VID, url });
  });

  test.each([
    "https://vm.tiktok.com/ZMabc123/",
    "https://www.tiktok.com/@user/video/7300000000000000000?lang=es",
  ])("tiktok %s", (url) => {
    expect(classifyUrl(url)).toEqual({ platform: "tiktok", videoId: null, url });
  });

  test.each([
    "https://www.youtube.com/playlist?list=PL1",
    "https://www.youtube.com/@canal",
    "https://www.tiktok.com/@user",
    "https://vimeo.com/1",
    "hola",
    "",
  ])("rejects %s", (url) => {
    expect(classifyUrl(url)).toBeNull();
  });
});

describe("parseUrlList", () => {
  test("dedupes same YouTube video in different forms and reports invalid lines", () => {
    const { items, invalid } = parseUrlList(
      `https://youtu.be/${VID}\n  https://www.youtube.com/watch?v=${VID}&t=5\n\nhttps://www.youtube.com/playlist?list=PL1\nhttps://www.tiktok.com/@u`
    );
    expect(items).toEqual([{ platform: "youtube", videoId: VID, url: `https://youtu.be/${VID}` }]);
    expect(invalid).toEqual([
      { url: "https://www.youtube.com/playlist?list=PL1", reason: "No es un vídeo de YouTube o TikTok." },
      { url: "https://www.tiktok.com/@u", reason: "No es un vídeo de YouTube o TikTok." },
    ]);
  });

  test("dedupes TikTok by URL without query", () => {
    const { items } = parseUrlList(
      "https://www.tiktok.com/@u/video/123?lang=es\r\nhttps://www.tiktok.com/@u/video/123"
    );
    expect(items).toHaveLength(1);
  });

  test("dedupes repeated invalid lines", () => {
    expect(parseUrlList("x\nx").invalid).toHaveLength(1);
  });
});
