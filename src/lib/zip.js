import { strToU8, zipSync } from "fflate";

export function buildZip(files) {
  const entries = {};
  for (const { name, content } of files) entries[name] = strToU8(content);
  return new Blob([zipSync(entries, { level: 6 })], { type: "application/zip" });
}
