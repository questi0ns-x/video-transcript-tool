import { PLATFORM_LABELS } from "./markdown.js";

const MAX_TITLE = 120;

function sanitize(title) {
  return (title || "")
    .replace(/[\\/:*?"<>|]/g, "")
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, MAX_TITLE)
    .replace(/[\s.]+$/, "");
}

export function buildFilename(result, used) {
  const base = sanitize(result.title) || sanitize(result.videoId) || "video";
  const suffix = ` - ${PLATFORM_LABELS[result.platform]}.md`;
  let name = `${base}${suffix}`;
  for (let n = 2; used.has(name.toLowerCase()); n++) {
    name = `${base} (${n})${suffix}`;
  }
  used.add(name.toLowerCase());
  return name;
}
