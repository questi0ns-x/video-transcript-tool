import { expect, test, vi } from "vitest";
import { createApi } from "./api";

const json = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });

test("submitJob posts url with access code", async () => {
  const fetchImpl = vi.fn(async () => json(200, { status: "done", result: { x: 1 } }));
  const api = createApi({ workerUrl: "https://w.dev/", accessCode: "abc", fetchImpl });
  expect(await api.submitJob("https://youtu.be/x")).toEqual({ status: "done", result: { x: 1 } });
  const [url, opts] = fetchImpl.mock.calls[0];
  expect(url).toBe("https://w.dev/jobs");
  expect(opts.method).toBe("POST");
  expect(opts.headers["X-Access-Code"]).toBe("abc");
  expect(JSON.parse(opts.body)).toEqual({ url: "https://youtu.be/x" });
});

test("401 throws AUTH error", async () => {
  const api = createApi({ workerUrl: "w", accessCode: "x", fetchImpl: async () => json(401, { detail: "no" }) });
  await expect(api.submitJob("u")).rejects.toMatchObject({ code: "AUTH", message: "Código de acceso incorrecto." });
  await expect(api.getJob("j")).rejects.toMatchObject({ code: "AUTH" });
});

test("getJob 404 becomes error status with detail", async () => {
  const api = createApi({
    workerUrl: "w",
    accessCode: "x",
    fetchImpl: async () => json(404, { detail: "El trabajo se perdió (el servidor se reinició)." }),
  });
  expect(await api.getJob("j")).toMatchObject({
    status: "error",
    error: "El trabajo se perdió (el servidor se reinició).",
  });
});

test("submitJob 400 becomes error status with detail", async () => {
  const api = createApi({ workerUrl: "w", accessCode: "x", fetchImpl: async () => json(400, { detail: "malo" }) });
  expect(await api.submitJob("u")).toMatchObject({ status: "error", error: "malo" });
});

test("network failure throws friendly error", async () => {
  const api = createApi({
    workerUrl: "w",
    accessCode: "x",
    fetchImpl: async () => {
      throw new TypeError("Failed to fetch");
    },
  });
  await expect(api.submitJob("u")).rejects.toMatchObject({ code: "NETWORK", message: "No se pudo conectar con el servicio." });
});
