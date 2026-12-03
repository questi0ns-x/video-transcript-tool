export const PLATFORM_LABELS = { youtube: "YouTube", tiktok: "TikTok" };

const SOURCE_LABELS = {
  manual: "subtítulos del creador",
  auto: "subtítulos automáticos",
  whisper: "voz a texto (Whisper)",
};

export function formatTimestamp(seconds) {
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`;
}

export function groupSegments(segments, maxSeconds = 20) {
  const blocks = [];
  let current = null;
  for (const seg of segments) {
    if (!current || seg.start - current.start >= maxSeconds) {
      current = { start: seg.start, texts: [] };
      blocks.push(current);
    }
    current.texts.push(seg.text);
  }
  return blocks.map((b) => ({ start: b.start, text: b.texts.join(" ").replace(/\s+/g, " ").trim() }));
}

export function toMarkdown(result) {
  const header = [
    ["Plataforma", PLATFORM_LABELS[result.platform]],
    ["Autor", result.author],
    ["URL", result.url],
    ["Duración", result.durationSeconds != null ? formatTimestamp(result.durationSeconds) : null],
    ["Idioma", result.language],
    ["Fuente", SOURCE_LABELS[result.source]],
  ]
    .filter(([, value]) => value != null && value !== "")
    .map(([label, value]) => `- ${label}: ${value}`)
    .join("\n");
  const body = groupSegments(result.segments)
    .map((b) => `[${formatTimestamp(b.start)}] ${b.text}`)
    .join("\n");
  return `# ${result.title || result.videoId}\n\n${header}\n\n## Transcripción\n\n${body}\n`;
}
