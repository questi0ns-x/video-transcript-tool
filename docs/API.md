# API de video-transcript-tool

## Resumen

La API transcribe vídeos de YouTube y TikTok y devuelve el mismo `.md` con
marcas de tiempo que se descarga desde la web, uno por vídeo.

- **URL base:** `https://video-transcript-worker.questi0ns-x.workers.dev`
- **Qué envías:** la URL de un vídeo.
- **Qué recibes:** el `.md` listo (`markdown`), su nombre de archivo
  (`filename`, por ejemplo `Me at the zoo - YouTube.md`) y los datos en bruto
  (título, autor, idioma y frases con sus segundos).
- **Vídeos sin subtítulos:** se transcriben con Whisper en el servidor propio,
  así que también funcionan.

Cada vídeo es una petición. Para varios vídeos se envían por separado y en
paralelo; la sección [Enviar varios vídeos](#enviar-varios-vídeos) trae el
código completo.

## Autenticación

Toda llamada lleva la clave de API en la cabecera `Authorization`:

```http
Authorization: Bearer <API_KEY>
```

- Sin cabecera o con una clave incorrecta, la API responde `401` con
  `{"detail": "Código de acceso incorrecto."}`.
- La clave es distinta del código de acceso de la web. Cambiar una no afecta a
  la otra.
- **Guárdala en el servidor de tu herramienta** (variable de entorno, por
  ejemplo `VTT_API_KEY`). CORS está abierto y la API se puede llamar desde el
  navegador, pero entonces la clave queda a la vista de quien abra la página.
- Si se filtra, se cambia en el Worker de Cloudflare (secreto `API_KEY`) y la
  anterior deja de valer al momento.

Este documento no incluye la clave; pídela a quien administra la herramienta.

## Cómo funciona: enviar y recoger

Cada vídeo se pide en dos pasos porque transcribir con Whisper tarda minutos y
Cloudflare corta las peticiones mucho antes.

```mermaid
flowchart LR
    A["Tu herramienta<br/>POST /jobs con la URL"] --> B{"¿YouTube con<br/>subtítulos?"}
    B -- sí --> C["done al instante<br/>con markdown y filename"]
    B -- "no, o TikTok" --> D["En cola: queued<br/>un vídeo detrás de otro"]
    D --> E["Whisper: running<br/>baja el audio y transcribe"]
    E --> F["done o error<br/>markdown o motivo del fallo"]
    A -- "si responde queued" --> G["GET /jobs/{jobId}<br/>cada 8 s hasta done o error"]
    G -- consulta --> D
```

1. **Enviar.** `POST /jobs` con la URL. Si es un YouTube con subtítulos y
   YouTube deja leerlos, la respuesta ya trae `status: "done"` con el `.md`.
2. **Recoger.** Si no (vídeo sin subtítulos, TikTok, o YouTube bloquea la
   lectura desde Cloudflare), la respuesta trae `status: "queued"` y un
   `jobId`. Consulta `GET /jobs/{jobId}` cada 8 segundos hasta que salga
   `done` o `error`.

| Tipo de vídeo | Camino | Tiempo típico |
| --- | --- | --- |
| YouTube con subtítulos | Al instante, o por el servidor si YouTube bloquea | 1–15 s |
| YouTube sin subtítulos | Whisper en el servidor | Unos 4,5 min por cada 12 min de vídeo, más la espera en cola |
| TikTok | Siempre por el servidor | 20–40 s por vídeo de 1 min, más la espera en cola |

Tu código debe aceptar siempre las dos respuestas: aunque un YouTube tenga
subtítulos, puede llegar como `queued`.

## Endpoints

| Método y ruta | Para qué | Respuesta normal |
| --- | --- | --- |
| `POST /jobs` | Enviar un vídeo | `200` con el estado (`done` o `queued`) |
| `GET /jobs/{jobId}` | Consultar un trabajo en cola | `200` con el estado |
| `GET /health` | Comprobar que la API está viva (sin clave) | `200` `{"status": "ok"}` |

### POST /jobs

Cuerpo JSON con un único campo, `url`. Valen enlaces de vídeo de YouTube
(`watch?v=`, `youtu.be/`, `shorts/`, `embed/`, `live/`) y de TikTok
(`tiktok.com/@usuario/video/…`, `vm.tiktok.com/…`, `vt.tiktok.com/…`). Listas
de reproducción, canales y perfiles no valen.

```http
POST /jobs
Authorization: Bearer <API_KEY>
Content-Type: application/json

{"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"}
```

### GET /jobs/{jobId}

Consulta un trabajo que quedó en cola. `jobId` son 32 caracteres
hexadecimales que devuelve `POST /jobs`.

```http
GET /jobs/5bec6bf19a3a4ed68ccbc02ca4f3e388
Authorization: Bearer <API_KEY>
```

### Solo el archivo: `?format=md`

Añadido a cualquiera de las dos llamadas, devuelve el `.md` en vez del JSON:

| Estado del trabajo | Código | Cuerpo |
| --- | --- | --- |
| Terminado | `200` | El `.md` (`text/markdown`); el nombre va en `Content-Disposition` |
| En cola o en marcha | `202` | El JSON de estado |
| Error | `422` | El JSON de estado, con el motivo en `error` |

## Respuestas

Las dos llamadas devuelven el mismo objeto de estado. Un vídeo terminado:

```json
{
  "jobId": null,
  "status": "done",
  "position": null,
  "error": null,
  "filename": "Me at the zoo - YouTube.md",
  "markdown": "# Me at the zoo\n\n- Plataforma: YouTube\n- Autor: jawed\n...",
  "result": {
    "platform": "youtube",
    "videoId": "jNQXAC9IVRw",
    "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    "title": "Me at the zoo",
    "author": "jawed",
    "durationSeconds": 19,
    "language": "en",
    "source": "manual",
    "segments": [{"start": 1.2, "duration": 2.16, "text": "All right, so here we are"}]
  }
}
```

Uno en cola:

```json
{"jobId": "5bec6bf19a3a4ed68ccbc02ca4f3e388", "status": "queued", "position": 2,
 "result": null, "error": null, "filename": null, "markdown": null}
```

| Campo | Qué contiene |
| --- | --- |
| `status` | `queued` (en cola), `running` (transcribiendo), `done` o `error` |
| `jobId` | Identificador para consultar; `null` si ya salió terminado |
| `position` | Puesto en la cola del servidor, solo en `queued` |
| `error` | Motivo del fallo, solo en `error` |
| `filename` | `<Título> - YouTube.md` o `<Título> - TikTok.md`, sin caracteres prohibidos y como mucho 120 de título |
| `markdown` | El `.md` completo, igual que en el zip de la web |
| `result.source` | `manual` (subtítulos del creador), `auto` (automáticos) o `whisper` (voz a texto) |
| `result.whisperReason` | Solo cuando `source` es `whisper`: por qué no se usaron subtítulos. `no_subtitles` (el vídeo no tiene pista utilizable; lo normal en TikTok), `subtitle_download_failed:<código>` (había subtítulos pero no se pudieron bajar tras 2 reintentos; `<código>` es el HTTP, p. ej. `429`, o el tipo de error de red) o `empty_vtt` (se bajaron pero venían vacíos). Campo opcional: no existe en los demás casos ni en los resultados que salen directamente del Worker |
| `result.language` | Idioma de la transcripción (`es`, `en`…) |
| `result.durationSeconds` | Duración en segundos; puede ser `null` |
| `result.segments` | Frases con `start` y `duration` en segundos |

### Formato del .md

```markdown
# Me at the zoo

- Plataforma: YouTube
- Autor: jawed
- URL: https://www.youtube.com/watch?v=jNQXAC9IVRw
- Duración: 00:19
- Idioma: en
- Fuente: subtítulos del creador

## Transcripción

[00:01] All right, so here we are, in front of the elephants...
```

Cada línea `[mm:ss]` (o `[hh:mm:ss]` en vídeos de más de una hora) agrupa
hasta 20 segundos de habla. Los datos de cabecera que no se conocen se omiten.

## Errores

Los fallos de un vídeo concreto llegan como `200` con `status: "error"`; los
códigos HTTP de error son para la petición en sí.

| Respuesta | Cuándo | Qué hacer |
| --- | --- | --- |
| `401` | Falta la clave o es incorrecta | Revisar la cabecera `Authorization` |
| `400` en `POST /jobs` | La URL no es un vídeo de YouTube o TikTok | No reintentar; marcar ese enlace como no válido |
| `400` en `GET /jobs/{jobId}` | `jobId` mal formado | Usar el `jobId` tal cual lo devolvió la API |
| `404` | El trabajo se perdió porque el servidor se reinició, o terminó hace más de 60 min | Volver a enviar la URL con `POST /jobs` |
| `503` | El servidor de transcripción no responde ahora mismo (reinicio, cambio de túnel) | Es temporal: seguir consultando; si dura más de 2 minutos, darlo por fallido |
| `200` con `status: "error"` | No se pudo transcribir | Leer `error`; no suele servir reintentar |

Mensajes de `error` habituales:

- *El vídeo dura más de 90 min (límite del servidor).*
- *El vídeo no tiene voz que transcribir.* (por ejemplo, solo música)
- *El servidor de transcripción está apagado o no responde.* (al enviar; se
  puede reintentar más tarde)
- *YouTube bloqueó al servidor…* o *No se pudo obtener el vídeo…* (privado,
  borrado o bloqueado por región)

## Enviar varios vídeos

No hay una llamada de lote: se envía cada URL con su propio `POST /jobs`, como
mucho 3 a la vez, y se recoge cada una por separado. Así lo hace la web, y un
vídeo que falla no tumba a los demás.

1. Quita las URL repetidas antes de enviar.
2. Envía las URL con un máximo de 3 envíos simultáneos.
3. Las que vuelven `done` ya están listas.
4. Las que vuelven `queued` se consultan con `GET /jobs/{jobId}` cada 8
   segundos (más espaciado cuanto más atrás estén en la cola).
5. Junta los resultados. Si dos vídeos se llaman igual, numera el segundo:
   `Título (2) - YouTube.md`.
6. Opcional: mete todos los `.md` en un zip.

El servidor transcribe con Whisper un vídeo detrás de otro. Una lista de 10
TikTok de 1 minuto tarda unos 3–4 minutos en total; los YouTube con subtítulos
salen en segundos aunque haya cola.

### JavaScript (Node 18 o superior)

```js
const BASE = "https://video-transcript-worker.questi0ns-x.workers.dev";
const HEADERS = {
  Authorization: `Bearer ${process.env.VTT_API_KEY}`,
  "Content-Type": "application/json",
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function call(path, options = {}) {
  const res = await fetch(BASE + path, { ...options, headers: HEADERS });
  const body = await res.json().catch(() => ({}));
  return { status: res.status, body };
}

// Transcribe un vídeo: envía y espera hasta done/error.
async function transcribe(url) {
  for (let attempt = 0; attempt < 2; attempt++) {
    const sent = await call("/jobs", { method: "POST", body: JSON.stringify({ url }) });
    if (sent.status !== 200) return { url, ok: false, error: sent.body.detail || `HTTP ${sent.status}` };
    let job = sent.body;
    let outages = 0;
    while (job.status === "queued" || job.status === "running") {
      const wait = job.status === "queued" ? 8000 * Math.min(job.position || 1, 4) : 8000;
      await sleep(wait);
      const polled = await call(`/jobs/${job.jobId}`);
      if (polled.status === 503 && ++outages < 15) continue; // ~2 min de margen
      if (polled.status === 404) break; // trabajo perdido: se reenvía
      if (polled.status !== 200) return { url, ok: false, error: polled.body.detail || `HTTP ${polled.status}` };
      job = polled.body;
      outages = 0;
    }
    if (job.status === "done") return { url, ok: true, filename: job.filename, markdown: job.markdown };
    if (job.status === "error") return { url, ok: false, error: job.error };
  }
  return { url, ok: false, error: "El trabajo se perdió dos veces." };
}

// Transcribe una lista con 3 envíos a la vez. Devuelve un resultado por URL, en el mismo orden.
export async function transcribeMany(urls, concurrency = 3) {
  const unique = [...new Set(urls.map((u) => u.trim()).filter(Boolean))];
  const results = new Array(unique.length);
  let next = 0;
  async function worker() {
    while (next < unique.length) {
      const i = next++;
      results[i] = await transcribe(unique[i]);
    }
  }
  await Promise.all(Array.from({ length: Math.min(concurrency, unique.length) }, worker));

  const used = new Set();
  for (const r of results.filter((r) => r.ok)) {
    let name = r.filename;
    for (let n = 2; used.has(name.toLowerCase()); n++) {
      name = r.filename.replace(/ - (YouTube|TikTok)\.md$/, ` (${n}) - $1.md`);
    }
    used.add(name.toLowerCase());
    r.filename = name;
  }
  return results;
}
```

Uso, guardando un zip con [JSZip](https://www.npmjs.com/package/jszip)
(`npm install jszip`):

```js
import { writeFile } from "node:fs/promises";
import JSZip from "jszip";

const results = await transcribeMany([
  "https://www.youtube.com/watch?v=jNQXAC9IVRw",
  "https://www.tiktok.com/@usuario/video/7300000000000000000",
]);
const zip = new JSZip();
for (const r of results) {
  if (r.ok) zip.file(r.filename, r.markdown);
}
const failed = results.filter((r) => !r.ok);
if (failed.length) zip.file("_errores.txt", failed.map((r) => `${r.url} — ${r.error}`).join("\n"));
await writeFile("transcripciones.zip", await zip.generateAsync({ type: "nodebuffer" }));
```

`transcribe` y `transcribeMany` funcionan igual en el navegador, cambiando
`process.env.VTT_API_KEY` por la clave (con el aviso de la sección
[Autenticación](#autenticación)).

### Python (3.9 o superior)

```python
import os, re, time, zipfile
from concurrent.futures import ThreadPoolExecutor

import requests  # pip install requests

BASE = "https://video-transcript-worker.questi0ns-x.workers.dev"
HEADERS = {"Authorization": f"Bearer {os.environ['VTT_API_KEY']}"}


def transcribe(url):
    for _ in range(2):
        r = requests.post(f"{BASE}/jobs", json={"url": url}, headers=HEADERS, timeout=60)
        if r.status_code != 200:
            return {"url": url, "ok": False, "error": r.json().get("detail", f"HTTP {r.status_code}")}
        job, outages = r.json(), 0
        while job["status"] in ("queued", "running"):
            wait = 8 * min(job.get("position") or 1, 4) if job["status"] == "queued" else 8
            time.sleep(wait)
            p = requests.get(f"{BASE}/jobs/{job['jobId']}", headers=HEADERS, timeout=60)
            if p.status_code == 503 and outages < 14:
                outages += 1
                continue
            if p.status_code == 404:
                break  # trabajo perdido: se reenvía
            if p.status_code != 200:
                return {"url": url, "ok": False, "error": p.json().get("detail", f"HTTP {p.status_code}")}
            job, outages = p.json(), 0
        if job["status"] == "done":
            return {"url": url, "ok": True, "filename": job["filename"], "markdown": job["markdown"]}
        if job["status"] == "error":
            return {"url": url, "ok": False, "error": job["error"]}
    return {"url": url, "ok": False, "error": "El trabajo se perdió dos veces."}


def transcribe_many(urls, concurrency=3):
    unique = list(dict.fromkeys(u.strip() for u in urls if u.strip()))
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(transcribe, unique))
    used = set()
    for r in (r for r in results if r["ok"]):
        name, n = r["filename"], 2
        while name.lower() in used:
            name = re.sub(r" - (YouTube|TikTok)\.md$", rf" ({n}) - \1.md", r["filename"])
            n += 1
        used.add(name.lower())
        r["filename"] = name
    return results


if __name__ == "__main__":
    results = transcribe_many([
        "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        "https://www.tiktok.com/@usuario/video/7300000000000000000",
    ])
    with zipfile.ZipFile("transcripciones.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for r in results:
            if r["ok"]:
                z.writestr(r["filename"], r["markdown"])
        errors = [f"{r['url']} — {r['error']}" for r in results if not r["ok"]]
        if errors:
            z.writestr("_errores.txt", "\n".join(errors))
```

## Límites y buenas prácticas

| Límite | Valor | Por qué |
| --- | --- | --- |
| Duración máxima por vídeo | 90 min | Lo que el servidor acepta transcribir |
| Vídeos con Whisper a la vez | 1 | El servidor los hace en fila, uno detrás de otro |
| Velocidad de Whisper | Unas 2,8 veces más rápido que la duración del vídeo (uno de 12 min, unos 4,5 min) | CPU del servidor, modelo `small` |
| Trabajos guardados | 60 min después de terminar | Recoge el resultado antes; pasado ese tiempo da `404` |
| Peticiones gratis de Cloudflare | 100.000 al día, sumando web y API | Plan gratuito |

- **Como mucho 3 envíos simultáneos.** Más no acelera nada: Whisper sigue
  haciendo un vídeo detrás de otro.
- **No consultes más de una vez cada 5 segundos por trabajo.** Lo ideal son 8
  segundos, más si el vídeo va atrás en la cola: cada consulta gasta del cupo
  diario.
- **Guarda el resultado al recibirlo.** La API no conserva un historial.
- **Los YouTube con subtítulos salen al momento** y no esperan la cola de
  Whisper.
- **Si el servidor se reinicia,** la dirección del túnel cambia y se reconecta
  solo en menos de un minuto. Mientras tanto verás `503`; los trabajos en
  marcha se pierden (`404`) y hay que reenviarlos.

## Chuleta con curl

```bash
BASE=https://video-transcript-worker.questi0ns-x.workers.dev
export VTT_API_KEY=...   # tu clave

# 1. Enviar un vídeo
curl -X POST "$BASE/jobs" \
  -H "Authorization: Bearer $VTT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://vm.tiktok.com/XXXX/"}'

# 2. Consultar cómo va (con el jobId de la respuesta anterior)
curl "$BASE/jobs/<jobId>" -H "Authorization: Bearer $VTT_API_KEY"

# 3. Descargar solo el .md cuando esté listo (202 = aún no)
curl "$BASE/jobs/<jobId>?format=md" -H "Authorization: Bearer $VTT_API_KEY" -o video.md

# YouTube con subtítulos: el .md en una sola llamada (si da 202, sigue con el paso 3)
curl -X POST "$BASE/jobs?format=md" \
  -H "Authorization: Bearer $VTT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.youtube.com/watch?v=jNQXAC9IVRw"}' -o video.md
```
