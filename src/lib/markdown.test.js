import { expect, test } from "vitest";
import { formatTimestamp, groupSegments, toMarkdown } from "./markdown";

test("formatTimestamp", () => {
  expect(formatTimestamp(0)).toBe("00:00");
  expect(formatTimestamp(65.9)).toBe("01:05");
  expect(formatTimestamp(3725)).toBe("01:02:05");
});

test("groups segments into blocks of at most 20s", () => {
  const segs = [0, 5, 12, 19.9, 20, 31].map((s) => ({ start: s, duration: 2, text: `t${s}` }));
  expect(groupSegments(segs)).toEqual([
    { start: 0, text: "t0 t5 t12 t19.9" },
    { start: 20, text: "t20 t31" },
  ]);
});

test("groupSegments collapses repeated whitespace from captions", () => {
  const segs = [
    { start: 0, duration: 2, text: "en la  orilla " },
    { start: 2, duration: 2, text: " del  río" },
  ];
  expect(groupSegments(segs)).toEqual([{ start: 0, text: "en la orilla del río" }]);
});

test("groupSegments of empty list", () => {
  expect(groupSegments([])).toEqual([]);
});

test("markdown header and blocks", () => {
  const md = toMarkdown({
    platform: "youtube",
    videoId: "x",
    url: "https://youtu.be/x",
    title: "Hola",
    author: "Canal",
    durationSeconds: 754,
    language: "es",
    source: "whisper",
    segments: [{ start: 65, duration: 2, text: "uno" }],
  });
  expect(md).toBe(
    "# Hola\n\n- Plataforma: YouTube\n- Autor: Canal\n- URL: https://youtu.be/x\n- Duración: 12:34\n- Idioma: es\n- Fuente: voz a texto (Whisper)\n\n## Transcripción\n\n[01:05] uno\n"
  );
});

test("markdown omits null fields and labels TikTok auto captions", () => {
  const md = toMarkdown({
    platform: "tiktok",
    videoId: "7300",
    url: "https://vm.tiktok.com/a",
    title: null,
    author: null,
    durationSeconds: null,
    language: null,
    source: "auto",
    segments: [{ start: 0, duration: 1, text: "a" }],
  });
  expect(md).toBe(
    "# 7300\n\n- Plataforma: TikTok\n- URL: https://vm.tiktok.com/a\n- Fuente: subtítulos automáticos\n\n## Transcripción\n\n[00:00] a\n"
  );
});
