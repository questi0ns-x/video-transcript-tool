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

test("polling slows down with queue position and while running", async () => {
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
  // posición 2 → 2 × 4000 ms
  await vi.advanceTimersByTimeAsync(7999);
  expect(api.getJob).toHaveBeenCalledTimes(0);
  await vi.advanceTimersByTimeAsync(1);
  expect(api.getJob).toHaveBeenCalledTimes(1);
  // posición 1 → 4000 ms
  await vi.advanceTimersByTimeAsync(4000);
  expect(api.getJob).toHaveBeenCalledTimes(2);
  // running → 2 × 4000 ms
  await vi.advanceTimersByTimeAsync(7999);
  expect(api.getJob).toHaveBeenCalledTimes(2);
  await vi.advanceTimersByTimeAsync(1);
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

test("server outage under two minutes does not fail a running job", async () => {
  const down = () => Object.assign(new Error("El servidor de transcripción está apagado o no responde."), { code: "NETWORK" });
  const getJob = vi.fn();
  for (let i = 0; i < 29; i++) getJob.mockRejectedValueOnce(down());
  getJob.mockResolvedValueOnce(done({ ok: 1 }));
  const rec = recorder();
  const p = runBatch([tt(1)], { submitJob: async () => queued("j"), getJob }, { onUpdate: rec.onUpdate });
  await vi.advanceTimersByTimeAsync(200000);
  await p;
  expect(rec.last(0).state).toBe("done");
});

test("server outage of 30 consecutive polls fails the item", async () => {
  const down = () => Object.assign(new Error("El servidor de transcripción está apagado o no responde."), { code: "NETWORK" });
  const getJob = vi.fn(async () => Promise.reject(down()));
  const rec = recorder();
  const p = runBatch([tt(1)], { submitJob: async () => queued("j"), getJob }, { onUpdate: rec.onUpdate });
  await vi.advanceTimersByTimeAsync(300000);
  await p;
  expect(rec.last(0)).toMatchObject({ state: "error", error: "El servidor de transcripción está apagado o no responde." });
  expect(getJob).toHaveBeenCalledTimes(30);
});

test("api maps Worker 503 on getJob to a retryable NETWORK error", async () => {
  const { createApi } = await import("./api");
  const api = createApi({
    workerUrl: "w",
    accessCode: "x",
    fetchImpl: async () => ({ status: 503, ok: false, json: async () => ({ detail: "El servidor de transcripción está apagado o no responde." }) }),
  });
  await expect(api.getJob("j")).rejects.toMatchObject({ code: "NETWORK", message: "El servidor de transcripción está apagado o no responde." });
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
