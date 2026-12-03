import { expect, test } from "vitest";
import { buildFilename } from "./filenames";

const r = (title, platform = "youtube", videoId = "abc") => ({ title, platform, videoId });

test("removes illegal chars, keeps emoji, numbers duplicates", () => {
  const used = new Set();
  expect(buildFilename(r('Qué: "pasa"? / 🔥'), used)).toBe("Qué pasa 🔥 - YouTube.md");
  expect(buildFilename(r('Qué: "pasa"? / 🔥'), used)).toBe("Qué pasa 🔥 (2) - YouTube.md");
  expect(buildFilename(r('Qué: "pasa"? / 🔥'), used)).toBe("Qué pasa 🔥 (3) - YouTube.md");
});

test("same title on different platforms does not collide", () => {
  const used = new Set();
  expect(buildFilename(r("Hola"), used)).toBe("Hola - YouTube.md");
  expect(buildFilename(r("Hola", "tiktok"), used)).toBe("Hola - TikTok.md");
});

test("empty title falls back to videoId, then 'video'", () => {
  const used = new Set();
  expect(buildFilename(r("", "tiktok", "7300"), used)).toBe("7300 - TikTok.md");
  expect(buildFilename(r(" ... ", "tiktok", null), used)).toBe("video - TikTok.md");
});

test("long titles are truncated and trailing dots/spaces removed", () => {
  const used = new Set();
  const name = buildFilename(r("a".repeat(300)), used);
  expect(name.length).toBeLessThanOrEqual(120 + " - YouTube.md".length);
  expect(buildFilename(r("Fin. . "), used)).toBe("Fin - YouTube.md");
});

test("control characters and newlines removed", () => {
  expect(buildFilename(r("a\nb\tc\u0007"), new Set())).toBe("a b c - YouTube.md");
});

test("case-insensitive duplicates (Windows/macOS) are numbered", () => {
  const used = new Set();
  buildFilename(r("Hola"), used);
  expect(buildFilename(r("HOLA"), used)).toBe("HOLA (2) - YouTube.md");
});
