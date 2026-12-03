import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { runBatch } from "./batch";

const yt = (id) => ({ platform: "youtube", videoId: id, url: `https://youtu.be/${id}` });
const tt = (n) => ({ platform: "tiktok", videoId: null, url: `https://vm.tiktok.com/${n}` });
const done = (r) => ({ jobId: null, status: "done", position: null, result: r, error: null });
const queued = (id, position = 1) => ({ jobId: id, status: "queued", position, result: null, error: null });
const failed = (msg) => ({ jobId: null, status: "error", position: null, result: null, error: msg });
const authError = () => Object.assign(new Error("Código de acceso incorrecto."), { code: "AUTH" });

function recorder() {
  const states = {};
  const onUpdate = (i, s) => {
    (states[i] ||= []).push(s);
  };
  const last = (i) => states[i].at(-1);
  return { states, onUpdate, last };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

test("immediate captions finish without polling", async () => {
  const api = { submitJob: vi.fn(async () => done({ title: "a" })), getJob: vi.fn() };
  const rec = recorder();
  await runBatch([yt("a")], api, { onUpdate: rec.onUpdate });
  expect(rec.last(0)).toEqual({ state: "done", position: null, result: { title: "a" }, error: null });
  expect(rec.states[0].map((s) => s.state)).toEqual(["submitting", "done"]);
  expect(api.getJob).not.toHaveBeenCalled();
});

test("queued job is polled every 4000ms until done", async () => {
  const api = {
    submitJob: vi.fn(async () => queued("j1", 2)),
    getJob: vi
      .fn()
      .mockResolvedValueOnce({ ...queued("j1", 1) })
      .mockResolvedValueOnce({ jobId: "j1", status: "running", position: null, result: null, error: null })
      .mockResolvedValueOnce(done({ title: "b" })),
  };
  const rec = recorder();
  const p = runBatch([tt(1)], api, { onUpdate: rec.onUpdate });
  await vi.advanceTimersByTimeAsync(3999);
  expect(api.getJob).toHaveBeenCalledTimes(0);
  await vi.advanceTimersByTimeAsync(1);
  expect(api.getJob).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(8000);
  await p;
  expect(rec.states[0].map((s) => s.state)).toEqual(["submitting", "waiting", "waiting", "running", "done"]);
  expect(rec.states[0][1].position).toBe(2);
  expect(rec.last(0).result).toEqual({ title: "b" });
});

test("lost job stops polling", async () => {
  const api = {
    submitJob: async () => queued("j1"),
    getJob: vi.fn(async () => failed("El trabajo se perdió (el servidor se reinició).")),
  };
  const rec = recorder();
  const p = runBatch([tt(1)], api, { onUpdate: rec.onUpdate });
  await vi.advanceTimersByTimeAsync(20000);
  await p;
  expect(rec.last(0)).toMatchObject({ state: "error", error: "El trabajo se perdió (el servidor se reinició)." });
  expect(api.getJob).toHaveBeenCalledTimes(1);
});

test("server down fails tiktok but youtube still completes", async () => {
  const api = {
    submitJob: async (url) =>
      url.includes("tiktok") ? failed("El servidor de transcripción está apagado o no responde.") : done({ t: 1 }),
    getJob: vi.fn(),
  };
  const rec = recorder();
  await runBatch([tt(1), yt("a")], api, { onUpdate: rec.onUpdate });
  expect(rec.last(0).state).toBe("error");
  expect(rec.last(1).state).toBe("done");
});

test("never more than 3 submits in flight", async () => {
  let inFlight = 0;
  let max = 0;
  const api = {
    submitJob: async () => {
      inFlight++;
      max = Math.max(max, inFlight);
      await new Promise((r) => setTimeout(r, 100));
      inFlight--;
      return done({});
    },
    getJob: vi.fn(),
  };
  const p = runBatch([1, 2, 3, 4, 5, 6, 7].map((n) => tt(n)), api, { onUpdate: () => {} });
  await vi.advanceTimersByTimeAsync(1000);
  await p;
  expect(max).toBe(3);
});

test("polling does not block new submits", async () => {
  const submitted = [];
  const api = {
    submitJob: async (url) => {
      submitted.push(url);
      return url.endsWith("4") ? done({}) : queued(url);
    },
    getJob: async () => queued("x"),
  };
  const ctrl = new AbortController();
  runBatch([1, 2, 3, 4].map((n) => tt(n)), api, { onUpdate: () => {}, signal: ctrl.signal });
  await vi.advanceTimersByTimeAsync(10);
  expect(submitted).toHaveLength(4);
  ctrl.abort();
  await vi.advanceTimersByTimeAsync(5000);
});

test("transient poll errors are retried, three in a row fail the item", async () => {
  const netErr = () => Object.assign(new Error("No se pudo conectar con el servicio."), { code: "NETWORK" });
  const api = {
    submitJob: async () => queued("j"),
    getJob: vi.fn().mockRejectedValueOnce(netErr()).mockResolvedValueOnce(done({ ok: 1 })),
  };
  const rec = recorder();
  const p = runBatch([tt(1)], api, { onUpdate: rec.onUpdate });
  await vi.advanceTimersByTimeAsync(8000);
  await p;
  expect(rec.last(0).state).toBe("done");

  const api2 = { submitJob: async () => queued("j"), getJob: vi.fn(async () => Promise.reject(netErr())) };
  const rec2 = recorder();
  const p2 = runBatch([tt(1)], api2, { onUpdate: rec2.onUpdate });
  await vi.advanceTimersByTimeAsync(20000);
  await p2;
  expect(rec2.last(0)).toMatchObject({ state: "error", error: "No se pudo conectar con el servicio." });
  expect(api2.getJob).toHaveBeenCalledTimes(3);
});

test("AUTH error fails every pending item and stops", async () => {
  const api = { submitJob: vi.fn(async () => Promise.reject(authError())), getJob: vi.fn() };
  const rec = recorder();
  await runBatch([tt(1), tt(2), tt(3), tt(4), tt(5)], api, { onUpdate: rec.onUpdate });
  for (let i = 0; i < 5; i++) {
    expect(rec.last(i)).toMatchObject({ state: "error", error: "Código de acceso incorrecto." });
  }
  expect(api.submitJob.mock.calls.length).toBeLessThanOrEqual(3);
});
