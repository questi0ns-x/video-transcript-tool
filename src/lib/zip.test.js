import { strFromU8, unzipSync } from "fflate";
import { expect, test } from "vitest";
import { buildZip } from "./zip";

test("zip contains the files with utf-8 names and content", async () => {
  const blob = buildZip([
    { name: "Qué pasa 🔥 - YouTube.md", content: "# Hola ñ" },
    { name: "_errores.txt", content: "x — y" },
  ]);
  const files = unzipSync(new Uint8Array(await blob.arrayBuffer()));
  expect(Object.keys(files)).toEqual(["Qué pasa 🔥 - YouTube.md", "_errores.txt"]);
  expect(strFromU8(files["Qué pasa 🔥 - YouTube.md"])).toBe("# Hola ñ");
  expect(blob.type).toBe("application/zip");
});
