function apiError(code, message) {
  return Object.assign(new Error(message), { code });
}

const errorStatus = (message) => ({ jobId: null, status: "error", position: null, result: null, error: message });

export function createApi({ workerUrl, accessCode, fetchImpl = (...args) => fetch(...args) }) {
  const base = workerUrl.replace(/\/$/, "");

  async function call(path, { method = "GET", body } = {}) {
    let res;
    try {
      res = await fetchImpl(`${base}${path}`, {
        method,
        headers: { "X-Access-Code": accessCode, ...(body ? { "Content-Type": "application/json" } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch {
      throw apiError("NETWORK", "No se pudo conectar con el servicio.");
    }
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (res.status === 401) throw apiError("AUTH", "Código de acceso incorrecto.");
    if (res.ok) return data;
    if (res.status === 400 || res.status === 404) return errorStatus(data?.detail || "Error en la petición.");
    throw apiError("NETWORK", data?.detail || "El servicio no está disponible ahora mismo.");
  }

  return {
    submitJob: (url) => call("/jobs", { method: "POST", body: { url } }),
    getJob: (jobId) => call(`/jobs/${encodeURIComponent(jobId)}`),
  };
}
