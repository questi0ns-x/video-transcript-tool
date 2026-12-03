const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
  "youtu.be",
]);
const TIKTOK_HOSTS = new Set(["tiktok.com", "www.tiktok.com", "m.tiktok.com"]);
const TIKTOK_SHORT_HOSTS = new Set(["vm.tiktok.com", "vt.tiktok.com"]);
const VIDEO_ID_RE = /^[a-zA-Z0-9_-]{11}$/;
const INVALID_REASON = "No es un vídeo de YouTube o TikTok.";

function youtubeId(url) {
  const parts = url.pathname.split("/").filter(Boolean);
  let id = null;
  if (url.hostname === "youtu.be") id = parts[0];
  else if (url.pathname === "/watch") id = url.searchParams.get("v");
  else if (["shorts", "embed", "live"].includes(parts[0])) id = parts[1];
  return id && VIDEO_ID_RE.test(id) ? id : null;
}

export function classifyUrl(raw) {
  if (!raw || raw.length > 2048) return null;
  let url;
  try {
    url = new URL(raw.trim());
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;
  const host = url.hostname.toLowerCase();
  if (YOUTUBE_HOSTS.has(host)) {
    const videoId = youtubeId(url);
    return videoId ? { platform: "youtube", videoId, url: raw } : null;
  }
  const isTiktokVideo =
    (TIKTOK_SHORT_HOSTS.has(host) && url.pathname.replace(/\//g, "") !== "") ||
    (TIKTOK_HOSTS.has(host) && /\/(video|v)\/\d+/.test(url.pathname));
  return isTiktokVideo ? { platform: "tiktok", videoId: null, url: raw } : null;
}

function dedupeKey(item) {
  if (item.platform === "youtube") return `yt:${item.videoId}`;
  const url = new URL(item.url);
  return `tt:${url.hostname.toLowerCase()}${url.pathname.replace(/\/$/, "")}`;
}

export function parseUrlList(text) {
  const items = [];
  const invalid = [];
  const seen = new Set();
  for (const line of text.split(/\r?\n/)) {
    const raw = line.trim();
    if (!raw) continue;
    const item = classifyUrl(raw);
    const key = item ? dedupeKey(item) : `bad:${raw}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (item) items.push(item);
    else invalid.push({ url: raw, reason: INVALID_REASON });
  }
  return { items, invalid };
}
