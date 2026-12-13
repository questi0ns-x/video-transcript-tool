# API de video-transcript-tool

Transcribe vídeos de YouTube y TikTok y devuelve el mismo `.md` (con marcas
de tiempo) que se descarga desde la web.

**Base:** `https://video-transcript-worker.questi0ns-x.workers.dev`

**Autenticación:** cabecera `Authorization: Bearer <API_KEY>` en todas las
llamadas. Sin ella, o con una clave incorrecta: `401`.

CORS está abierto, así que se puede llamar desde un servidor o desde el
navegador. Si la llamas desde el navegador, la clave queda a la vista de quien
abra la página: mejor desde el servidor de tu herramienta.

## Cómo funciona: enviar y recoger

Un vídeo con subtítulos (YouTube) suele salir al instante. Uno sin subtítulos
o un TikTok pasa por Whisper en el servidor y tarda minutos (Whisper va unas 2,8
veces más rápido que el vídeo: uno de 12 min tarda unos 4,5 min; uno detrás de otro). Por eso son dos pasos:

1. `POST /jobs` con la URL. Responde con el resultado (`status: "done"`) o con
   un `jobId` en cola (`status: "queued"`).
2. Si no ha terminado, consulta `GET /jobs/{jobId}` cada 5–10 s hasta que
   `status` sea `done` o `error`.

Para una lista, envía cada URL por separado (de 3 en 3, por ejemplo) y
recoge cada una.

## `POST /jobs`

```http
POST /jobs
Authorization: Bearer <API_KEY>
Content-Type: application/json

{"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"}
```

Respuesta (`200`):

```json
{
  "jobId": null,
  "status": "done",
  "position": null,
  "error": null,
  "filename": "Me at the zoo - YouTube.md",
  "markdown": "# Me at the zoo\n\n- Plataforma: YouTube\n...\n## Transcripción\n\n[00:01] All right, so here we are...\n",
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

En cola:

```json
{"jobId": "5bec6bf19a3a4ed68ccbc02ca4f3e388", "status": "queued", "position": 2,
 "result": null, "error": null, "filename": null, "markdown": null}
```

Errores:
- `400`: no es un vídeo de YouTube o TikTok (listas, canales y perfiles no valen).
- `200` con `status: "error"`: no se pudo transcribir; el motivo va en `error`
  (vídeo de más de 90 min, sin voz, servidor apagado…).

## `GET /jobs/{jobId}`

Mismo formato de respuesta. `status` pasa por `queued` (con `position` en la
cola) → `running` → `done` o `error`.

- `400`: `jobId` mal formado.
- `404`: el trabajo se perdió (el servidor se reinició); vuelve a enviarlo.
- `503`: el servidor no responde ahora mismo (reinicio, cambio de túnel).
  Es temporal: sigue consultando; si dura más de ~2 min, dalo por fallido.

## Solo el `.md`: `?format=md`

Añade `?format=md` a cualquiera de las dos llamadas:

- Terminado: `200`, cuerpo `text/markdown` y el nombre del archivo en
  `Content-Disposition`.
- En cola o en marcha: `202` con el JSON de estado.
- Error: `422` con el JSON de estado.

## Campos

| Campo | Qué es |
|---|---|
| `status` | `queued`, `running`, `done` o `error` |
| `position` | Puesto en la cola (solo en `queued`) |
| `filename` | `<Título> - YouTube.md` o `<Título> - TikTok.md` |
| `markdown` | El `.md` completo, igual que en el zip de la web |
| `result.source` | `manual` (subtítulos del creador), `auto` (automáticos) o `whisper` |
| `result.segments` | Frases con `start` y `duration` en segundos |

## Ejemplo (JavaScript, desde un servidor)

```js
const BASE = "https://video-transcript-worker.questi0ns-x.workers.dev";
const headers = { Authorization: `Bearer ${process.env.VTT_API_KEY}`, "Content-Type": "application/json" };

async function transcribe(url) {
  let r = await fetch(`${BASE}/jobs`, { method: "POST", headers, body: JSON.stringify({ url }) });
  if (!r.ok) throw new Error((await r.json()).detail);
  let job = await r.json();
  let fails = 0;
  while (job.status === "queued" || job.status === "running") {
    await new Promise((res) => setTimeout(res, 8000));
    r = await fetch(`${BASE}/jobs/${job.jobId}`, { headers });
    if (r.status === 503 && ++fails < 15) continue;
    if (!r.ok) throw new Error((await r.json()).detail);
    job = await r.json();
    fails = 0;
  }
  if (job.status === "error") throw new Error(job.error);
  return { filename: job.filename, markdown: job.markdown };
}
```

## Ejemplo (curl)

```bash
curl -X POST "$BASE/jobs" -H "Authorization: Bearer $VTT_API_KEY" \
  -H "Content-Type: application/json" -d '{"url":"https://vm.tiktok.com/XXXX/"}'
curl "$BASE/jobs/<jobId>?format=md" -H "Authorization: Bearer $VTT_API_KEY" -o video.md
```
