// ~2 min de fallos seguidos (reinicio del servidor, cambio de URL del
// tunel) antes de dar el video por fallido.
const MAX_POLL_FAILURES = 30;
const MAX_POSITION_FACTOR = 8;

// Sondear menos cuanto mas atras en la cola: ahorra peticiones del plan
// gratuito de Cloudflare en lotes grandes.
function nextDelay(status, pollMs) {
  if (status?.status === "running") return pollMs * 2;
  if (status?.status === "queued") return pollMs * Math.min(Math.max(status.position || 1, 1), MAX_POSITION_FACTOR);
  return pollMs;
}

function sleep(ms, signal) {
  return new Promise((resolve) => {
    const id = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(id);
      resolve();
    });
  });
}

function semaphore(limit) {
  let active = 0;
  const waiting = [];
  return {
    async acquire() {
      if (active < limit) {
        active++;
        return;
      }
      await new Promise((resolve) => waiting.push(resolve));
    },
    release() {
      const next = waiting.shift();
      if (next) next();
      else active--;
    },
  };
}

/**
 * Procesa una lista de videos: como mucho `concurrency` envios a la vez;
 * los trabajos que quedan en el servidor se sondean cada `pollMs` sin
 * ocupar hueco. Un fallo solo afecta a su video, salvo el de codigo de
 * acceso, que para el lote entero.
 */
export async function runBatch(items, api, { concurrency = 3, pollMs = 4000, onUpdate, signal } = {}) {
  const gate = semaphore(concurrency);
  const finished = new Set();
  let authError = null;

  const update = (i, state, extra = {}) => {
    if (finished.has(i)) return;
    if (state === "done" || state === "error") finished.add(i);
    onUpdate(i, { state, position: null, result: null, error: null, ...extra });
  };

  const fromStatus = (i, status) => {
    if (status.status === "done") update(i, "done", { result: status.result });
    else if (status.status === "error") update(i, "error", { error: status.error });
    else if (status.status === "running") update(i, "running");
    else update(i, "waiting", { position: status.position ?? null });
  };

  const stopped = () => authError || signal?.aborted;

  async function runOne(item, i) {
    await gate.acquire();
    let status;
    try {
      if (stopped()) return;
      update(i, "submitting");
      status = await api.submitJob(item.url);
    } catch (err) {
      if (err.code === "AUTH") authError = err;
      else update(i, "error", { error: err.message });
      return;
    } finally {
      gate.release();
    }
    fromStatus(i, status);

    const jobId = status.jobId;
    let failures = 0;
    let delay = nextDelay(status, pollMs);
    while (!finished.has(i) && !stopped()) {
      await sleep(delay, signal);
      if (stopped()) return;
      delay = pollMs;
      try {
        const current = await api.getJob(jobId);
        fromStatus(i, current);
        delay = nextDelay(current, pollMs);
        failures = 0;
      } catch (err) {
        if (err.code === "AUTH") {
          authError = err;
          return;
        }
        if (++failures >= MAX_POLL_FAILURES) update(i, "error", { error: err.message });
      }
    }
  }

  await Promise.all(items.map((item, i) => runOne(item, i)));

  if (authError) {
    items.forEach((_, i) => update(i, "error", { error: authError.message }));
  }
}
