# Video Transcript Tool (YouTube + TikTok, por lotes) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pegar una lista de URLs de YouTube/TikTok y descargar un `.zip` con un `.md` por vídeo (con marcas de tiempo), gratis, usando subtítulos cuando existan y Whisper en un servidor propio cuando no.

**Architecture:** Frontend React/Vite en GitHub Pages que gestiona la cola y arma el zip en el navegador. Worker Python de Cloudflare que sirve los subtítulos de YouTube y reenvía lo demás al servidor. Servidor FastAPI en un VPS Debian 12 (`yt-dlp` + `faster-whisper`) expuesto con un túnel rápido de Cloudflare que registra su URL en el Worker.

**Tech Stack:** React 19 + Vite 8 + Tailwind 4 + `fflate` + Vitest · Cloudflare Python Worker (FastAPI, `youtube-transcript-api`, KV) · Python 3.11 + FastAPI + `yt-dlp` + `faster-whisper` + pytest · `cloudflared` · systemd.

**Spec:** `docs/superpowers/specs/2026-12-03-video-transcript-tool-design.md`

## Global Constraints

- Coste cero: sin servicios de pago ni con cuota que se agote.
- Repo nuevo `questi0ns-x/video-transcript-tool`; el repo, Worker `yt-transcript-worker` y web actuales no se tocan.
- Nombre de archivo: `<Título> - YouTube.md` / `<Título> - TikTok.md`; caracteres `\ / : * ? " < > |` eliminados; duplicados `<Título> (2) - YouTube.md`.
- Cabecera `.md`: Plataforma, Autor, URL, Duración, Idioma, Fuente (`subtítulos del creador` | `subtítulos automáticos` | `voz a texto (Whisper)`), luego `## Transcripción` con bloques `[mm:ss] texto` de máx. 20 s.
- Preferencia de subtítulos: manuales es/en → automáticos es/en → cualquiera. Whisper detecta idioma.
- Whisper por defecto: `small`, `int8`, 3 hilos, CPU, un trabajo a la vez; duración máxima 90 min.
- Servidor escucha solo en `127.0.0.1`; al exterior solo por el túnel.
- Todos los endpoints del Worker salvo `/health` y `/register` exigen el código de acceso (`ACCESS_CODE`).
- TikTok va siempre al servidor. YouTube con 503 en el Worker también.
- Textos de la interfaz en español.
- Fuera de alcance: playlists, canales, perfiles, Instagram, traducción, cuentas.

## Review Focus

1. Vídeo de más de 90 min → el servidor lo rechaza **antes** de descargar audio con "El vídeo dura más de 90 min (límite del servidor)." (test en Task 4).
2. Títulos con caracteres prohibidos, emojis, vacíos o repetidos → nombre válido y único en el zip (test en Task 8).
3. Servidor apagado o URL del túnel caducada → ese vídeo falla con "El servidor de transcripción está apagado o no responde."; los vídeos con subtítulos terminan y el zip se puede descargar (tests en Task 7 y Task 9).
4. Servidor reiniciado a mitad de lote → `GET /jobs/{id}` devuelve 404 → el vídeo pasa a error "El trabajo se perdió (el servidor se reinició)." y deja de sondear (test en Task 9).
5. Líneas basura o repetidas (playlist, canal, perfil TikTok, espacios, `youtu.be/X` y `watch?v=X` del mismo vídeo) → duplicados unificados, el resto marcado como no soportado sin llamar al backend (test en Task 8).

---

## Shared data shapes (used by every task)

**TranscriptResult** (JSON, mismo formato del Worker y del servidor):
```json
{
  "platform": "youtube" | "tiktok",
  "videoId": "string",
  "url": "string",
  "title": "string | null",
  "author": "string | null",
  "durationSeconds": "number | null",
  "language": "string | null",
  "source": "manual" | "auto" | "whisper",
  "segments": [{ "start": 0.0, "duration": 2.5, "text": "..." }]
}
```

**JobStatus** (JSON):
```json
{ "jobId": "string | null", "status": "queued" | "running" | "done" | "error",
  "position": "int | null", "result": "TranscriptResult | null", "error": "string | null" }
```

**Headers:** navegador → Worker `X-Access-Code`; Worker → servidor y servidor → Worker `/register`: `X-Server-Secret`.

## File structure (repo nuevo `video-transcript-tool/`)

```
src/lib/urls.js          clasificar y limpiar la lista de URLs
src/lib/markdown.js      agrupar segmentos, timestamps, .md
src/lib/filenames.js     nombres de archivo únicos y válidos
src/lib/zip.js           zip con fflate
src/lib/api.js           cliente del Worker
src/lib/batch.js         cola del lote (concurrencia + sondeo)
src/components/AccessCodeGate.jsx, BatchForm.jsx, BatchList.jsx
src/App.jsx              pantalla de lotes
worker/src/logic.py      lógica pura (sin imports de `workers`), testeable
worker/src/main.py       endpoints
worker/tests/test_logic.py
server/app/config.py     Settings desde variables de entorno
server/app/subtitles.py  elegir pista + parsear VTT
server/app/extract.py    yt-dlp + whisper → TranscriptResult
server/app/jobs.py       cola en memoria
server/app/main.py       FastAPI
server/app/register.py   registra la URL del túnel en el Worker
server/tests/...
server/deploy/           install.sh + unidades systemd
```

---

### Task 1: Prueba rápida de `yt-dlp` en el VPS — HECHA 2026-12-03

Resultado: funciona sin cookies ni PO token con Deno en `/root/.deno/bin`
y `yt-dlp[default,curl-cffi]`. Las dependencias de Task 3/12 se ajustan
(sin `bgutil` por defecto). Pasos originales, como referencia:

El usuario ejecuta los comandos por SSH; el implementador le pasa los comandos y lee la salida.

- [ ] **Step 1: Instalar herramientas en el VPS**

```bash
apt update && apt install -y ffmpeg python3-venv curl
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install yt-dlp
```
Expected: `yt-dlp --version` imprime una versión.

- [ ] **Step 2: Probar TikTok y YouTube sin mitigación**

```bash
yt-dlp --skip-download --print "%(title)s | %(duration)s" "<URL TikTok pública>"
yt-dlp -f bestaudio -o /tmp/yt.%(ext)s "<URL YouTube pública>"
```
Expected: título y duración de TikTok; YouTube descarga audio **o** falla con "Sign in to confirm you're not a bot".

- [ ] **Step 3: Si YouTube falla, probar con el proveedor de PO Token**

```bash
apt install -y docker.io
docker run -d --restart unless-stopped --name bgutil -p 127.0.0.1:4416:4416 brainicism/bgutil-ytdlp-pot-provider
uv tool install yt-dlp --with bgutil-ytdlp-pot-provider --force
yt-dlp -f bestaudio -o /tmp/yt.%(ext)s "<URL YouTube pública>"
```
Expected: descarga correcta. Si sigue fallando, repetir con `--cookies /root/yt-cookies.txt` (cookies exportadas de una cuenta de Google **secundaria** con la extensión "Get cookies.txt LOCALLY").

- [ ] **Step 4: Anotar el resultado** en `docs/superpowers/specs/...-design.md` §8 (qué mitigación hace falta). Si nada funciona con YouTube, parar y hablar con el usuario antes de seguir.

---

### Task 2: Repo nuevo a partir de la base

**Files:**
- Create: `D:\Business\Github Tools\video-transcript-tool\` (copia de `yt-transcript-tool-main` sin `node_modules`, `.venv`, `.wrangler`)
- Modify: `vite.config.js`, `package.json`, `index.html`, `worker/wrangler.jsonc`, `worker/package.json`, `worker/pyproject.toml`, `.gitignore`, `README.md`
- Delete: `worker/src/youtube.js`, `src/providers/`, `src/utils/`, `src/components/TranscriptViewer.jsx`

- [ ] **Step 1: Copiar la base y `git init`** (incluye `docs/superpowers/` con spec y este plan).
- [ ] **Step 2: Renombrar:** Vite `base: "/video-transcript-tool/"`; `package.json` name `video-transcript-frontend`; Worker `name: "video-transcript-worker"` en `wrangler.jsonc`, `worker/package.json`, `pyproject.toml`; `<title>`/meta de `index.html` → "Transcripciones de YouTube y TikTok por lotes".
- [ ] **Step 3: KV nuevo:** el usuario ejecuta `cd worker && npx wrangler kv namespace create TRANSCRIPT_CACHE`; poner el `id` en `wrangler.jsonc`.
- [ ] **Step 4: Borrar los archivos de la lista Delete** y dejar `App.jsx` como placeholder que compila.
- [ ] **Step 5: Añadir tests:** `npm i -D vitest` + `npm i fflate`, script `"test": "vitest run"`; en `worker/pyproject.toml` grupo dev `pytest`.
- [ ] **Step 6: Verificar** `npm run build` → OK, `npm test` → "No test files found" sin error de config (`passWithNoTests: true`).
- [ ] **Step 7: Commit** `chore: scaffold video-transcript-tool from yt-transcript-tool`.

---

### Task 3: Servidor — elegir subtítulos y parsear VTT

**Files:**
- Create: `server/pyproject.toml` (deps: `fastapi`, `uvicorn`, `yt-dlp[default,curl-cffi]`, `faster-whisper`, `requests`; dev: `pytest`, `httpx`; Python `>=3.11`), `server/app/__init__.py`, `server/app/subtitles.py`
- Test: `server/tests/test_subtitles.py`

**Interfaces:**
- Produces: `pick_track(info: dict) -> tuple[str, str, str] | None` → `(lang, source, url)` con `source` en `"manual"|"auto"`; `parse_vtt(text: str) -> list[dict]` → segmentos `{start, duration, text}`.

- [ ] **Step 1: Tests**

```python
def test_pick_prefers_manual_es():
    info = {"subtitles": {"en": [{"ext": "vtt", "url": "u-en"}], "es": [{"ext": "vtt", "url": "u-es"}]},
            "automatic_captions": {}}
    assert pick_track(info) == ("es", "manual", "u-es")

def test_pick_auto_uses_original_not_translation():
    # YouTube lista traducciones automáticas a todos los idiomas; solo "-orig" es el audio real
    info = {"subtitles": {}, "automatic_captions": {
        "es": [{"ext": "vtt", "url": "translated"}], "en-orig": [{"ext": "vtt", "url": "orig"}]}}
    assert pick_track(info) == ("en", "auto", "orig")

def test_pick_none_when_empty():
    assert pick_track({"subtitles": {}, "automatic_captions": {}}) is None

def test_parse_vtt_dedupes_rolling_lines():
    vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nhola mundo\n\n00:00:02.000 --> 00:00:04.000\nhola mundo\nqué tal\n"
    segs = parse_vtt(vtt)
    assert [s["text"] for s in segs] == ["hola mundo", "qué tal"]
    assert segs[1]["start"] == 2.0

def test_parse_vtt_strips_tags():
    vtt = "WEBVTT\n\n00:01:00.500 --> 00:01:02.000\n<c>uno</c><00:01:01.000><c> dos</c>\n"
    assert parse_vtt(vtt) == [{"start": 60.5, "duration": 1.5, "text": "uno dos"}]
```

- [ ] **Step 2: Run** `cd server && uv run pytest tests/test_subtitles.py -v` → FAIL (import error).
- [ ] **Step 3: Implementar** en `server/app/subtitles.py`. Orden de `pick_track`: manual `es`, `en`; auto `es-orig`, `en-orig`; manual cualquiera; auto cualquier clave que acabe en `-orig`; si no, `None`. Solo formatos `ext == "vtt"`. El idioma devuelto es la clave sin `-orig`. `parse_vtt`: quitar etiquetas `<...>`, y por cada cue emitir solo las líneas que no coincidan con la última línea emitida.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(server): subtitle track selection and VTT parsing`.

---

### Task 4: Servidor — extracción (`yt-dlp` + Whisper)

**Files:**
- Create: `server/app/config.py`, `server/app/extract.py`
- Test: `server/tests/test_extract.py`

**Interfaces:**
- Consumes: `pick_track`, `parse_vtt` (Task 3).
- Produces:
  - `Settings` (dataclass) con `from_env()`: `server_secret` (`SERVER_SECRET`, obligatorio), `whisper_model="small"`, `whisper_compute="int8"`, `whisper_threads=3`, `max_duration_min=90`, `cookies_file=None` (`COOKIES_FILE`, se usa solo si existe), `job_ttl_min=60`, `worker_url=None` (`WORKER_URL`), `tunnel_metrics_url="http://127.0.0.1:20241"`.
  - `class ExtractError(Exception)` con mensaje para el usuario.
  - `extract(url: str, settings: Settings, ydl_factory=yt_dlp.YoutubeDL, transcriber=None) -> dict` (TranscriptResult).

- [ ] **Step 1: Tests** (con un `FakeYDL` cuyo `extract_info` devuelve un `info` fijo y registra si se pidió descarga; `transcriber` falso devuelve `("es", [{"start":0,"duration":3,"text":"hola"}])`):

```python
def test_too_long_rejected_before_download():
    ydl = FakeYDL(info={"id": "a", "duration": 91 * 60, "subtitles": {}, "automatic_captions": {}})
    with pytest.raises(ExtractError, match="dura más de 90 min"):
        extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=ydl, transcriber=fake)
    assert ydl.downloaded is False

def test_uses_subtitles_when_present(monkeypatch): ...
    # info con subtítulos manuales "es"; requests.get del VTT parcheado → source "manual", sin descarga

def test_falls_back_to_whisper():
    # info sin subtítulos → descarga audio, llama a transcriber, result["source"] == "whisper", language "es"

def test_result_shape_tiktok():
    # extractor "TikTok" → platform "tiktok", title = info["title"] or info["description"][:80], author = info["uploader"]
```

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implementar `extract`**: `extract_info(url, download=False)` con opciones `quiet`, `cookiefile` si existe; comprobar duración; `pick_track` → descargar VTT con `requests` → `parse_vtt`; si no hay pista, segunda llamada con `format: "bestaudio"`, `outtmpl` en un `tempfile.TemporaryDirectory()` y `download=True`, luego `transcriber(path)`. El transcriber por defecto carga una única vez `WhisperModel(settings.whisper_model, device="cpu", compute_type=settings.whisper_compute, cpu_threads=settings.whisper_threads)` y usa `transcribe(path, vad_filter=True)`. Los errores de `yt_dlp.utils.DownloadError` se convierten en `ExtractError` con mensaje en español (si contiene "not a bot": "YouTube bloqueó al servidor; renueva las cookies.").
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(server): extract transcript via yt-dlp subtitles or Whisper`.

---

### Task 5: Servidor — cola de trabajos y API

**Files:**
- Create: `server/app/jobs.py`, `server/app/main.py`
- Test: `server/tests/test_jobs.py`, `server/tests/test_api.py`

**Interfaces:**
- Consumes: `extract`, `ExtractError`, `Settings` (Task 4).
- Produces:
  - `class JobQueue(processor: Callable[[str], dict], ttl_seconds: int)` con `submit(url) -> str`, `get(job_id) -> dict | None` (JobStatus), `start()` (hilo único), `process_next() -> bool` (procesa uno; para tests).
  - `create_app(settings: Settings, queue: JobQueue) -> FastAPI` con `POST /jobs` `{url}` → JobStatus, `GET /jobs/{job_id}` → JobStatus o 404, `GET /health`. Sin `X-Server-Secret` correcto → 401.
  - Módulo ejecutable: `uvicorn app.main:app --host 127.0.0.1 --port 8787`.

- [ ] **Step 1: Tests**

```python
def test_positions_and_sequential():
    q = JobQueue(processor=lambda url: {"url": url}, ttl_seconds=60)
    a, b = q.submit("u1"), q.submit("u2")
    assert q.get(a)["position"] == 1 and q.get(b)["position"] == 2
    q.process_next()
    assert q.get(a)["status"] == "done" and q.get(b)["position"] == 1

def test_extract_error_becomes_job_error():
    def boom(url): raise ExtractError("sin audio")
    q = JobQueue(processor=boom, ttl_seconds=60); j = q.submit("u"); q.process_next()
    assert q.get(j) == {"jobId": j, "status": "error", "position": None, "result": None, "error": "sin audio"}

def test_unexpected_exception_does_not_kill_queue(): ...  # RuntimeError → error genérico "Error inesperado en el servidor."; siguiente trabajo se procesa

def test_expired_jobs_are_forgotten(): ...  # con reloj inyectable: tras ttl, get() → None

def test_api_requires_secret(client): assert client.post("/jobs", json={"url": "x"}).status_code == 401
def test_api_unknown_job_404(client): assert client.get("/jobs/nope", headers=H).status_code == 404
def test_api_roundtrip(client): ...  # POST → queued; process_next(); GET → done
```

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implementar.** `JobQueue` con `threading.Lock`, `collections.deque` de ids pendientes, `uuid4().hex` como id, `time.monotonic` inyectable. Comparar secreto con `hmac.compare_digest`.
- [ ] **Step 4: Run** `uv run pytest -v` → PASS (todo `server/tests`).
- [ ] **Step 5: Commit** `feat(server): in-memory job queue and FastAPI endpoints`.

---

### Task 6: Servidor — registro de la URL del túnel

**Files:**
- Create: `server/app/register.py`
- Test: `server/tests/test_register.py`

**Interfaces:**
- Produces: `read_tunnel_url(metrics_url: str, http=requests) -> str | None` (lee `GET {metrics_url}/quicktunnel` → `{"hostname": "x.trycloudflare.com"}` → `"https://x.trycloudflare.com"`); `register_once(settings, last_url: str | None, http=requests) -> str | None` (si la URL cambió, `POST {worker_url}/register` con `{"url": ...}` y `X-Server-Secret`; devuelve la URL registrada); `main()` bucle cada 30 s.

- [ ] **Step 1: Tests** con un `http` falso: URL nueva → un POST con cabecera y cuerpo correctos; misma URL → ningún POST; métricas caídas → `None` y ningún POST; Worker devuelve 500 → devuelve `last_url` (reintentará).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(server): register quick tunnel URL with the Worker`.

---

### Task 7: Worker — código de acceso, `/jobs`, `/register`

**Files:**
- Create: `worker/src/logic.py`, `worker/tests/test_logic.py`
- Modify: `worker/src/main.py` (quitar `/metadata` y `OEMBED_ENDPOINTS`; CORS `allow_methods=["GET","POST"]`, orígenes `https://questi0ns-x.github.io`, `http://localhost:5173`)

**Interfaces:**
- Produces (en `logic.py`, sin imports de `workers`):
  - `classify_url(url: str) -> tuple[str, str | None] | None` → `("youtube", video_id)`, `("tiktok", None)` o `None`.
  - `access_ok(provided: str | None, expected: str | None) -> bool` (falso si `expected` vacío).
  - `youtube_result(video_id, url, meta, chosen_lang, is_generated, segments) -> dict` (TranscriptResult, `source` `"auto"|"manual"`, `durationSeconds` = fin del último segmento).
  - `done_status(result) -> dict`, `server_down_status() -> dict` (JobStatus `error` con "El servidor de transcripción está apagado o no responde.").
- Endpoints en `main.py`:
  - `POST /jobs` `{url}` + `X-Access-Code`: si YouTube, intenta subtítulos (función actual refactorizada, con caché KV) → `done_status`; si no hay subtítulos, 503 de YouTube o TikTok → reenvía `POST {server}/jobs`; servidor inalcanzable → `server_down_status()` con HTTP 200 (error por vídeo, no del lote).
  - `GET /jobs/{id}` + `X-Access-Code`: reenvía; 404 del servidor → 404 `{"detail": "El trabajo se perdió (el servidor se reinició)."}`; inalcanzable → `server_down_status()`.
  - `POST /register` `{url}` + `X-Server-Secret` (`SERVER_SECRET`): exige `https://`, guarda en KV clave `server_url`.
  - URL del servidor: variable `SERVER_URL` si existe; si no, KV `server_url`.
  - `GET /transcript` se mantiene, ahora también exige código.

- [ ] **Step 1: Tests de `logic.py`**: `classify_url` (watch, youtu.be, shorts, live, `vm.tiktok.com/xyz`, `tiktok.com/@u/video/123` → tiktok; `youtube.com/playlist?list=…`, `youtube.com/@canal`, `tiktok.com/@u` → `None`); `access_ok("a","a")` True, `access_ok("a","")` False, `access_ok(None,"a")` False; `youtube_result` con `is_generated=True` → `source == "auto"`.
- [ ] **Step 2: Run** `cd worker && uv run pytest tests -v` → FAIL. **Step 3: Implementar `logic.py`** (portar `extractYoutubeVideoId` de la base). **Step 4: Run** → PASS.
- [ ] **Step 5: Reescribir endpoints en `main.py`** usando `logic.py`.
- [ ] **Step 6: Verificar a mano** con `uv run pywrangler dev` y `.dev.vars` (`ACCESS_CODE=test`, `SERVER_SECRET=s`, `SERVER_URL=http://localhost:8787`), sin servidor arrancado:
  - `curl -X POST localhost:8787/jobs` sin cabecera → 401.
  - Vídeo YouTube con subtítulos → `status: "done"` con `segments`.
  - URL TikTok → `status: "error"`, "El servidor de transcripción está apagado o no responde."
  (Puerto del Worker: usar `--port 8788` para no chocar con el servidor.)
- [ ] **Step 7: Commit** `feat(worker): batch job endpoints, access code and tunnel registration`.

---

### Task 8: Frontend — URLs, markdown, nombres, zip

**Files:**
- Create: `src/lib/urls.js`, `src/lib/markdown.js`, `src/lib/filenames.js`, `src/lib/zip.js`
- Test: `src/lib/*.test.js`

**Interfaces:**
- Produces:
  - `classifyUrl(raw: string) -> {platform: "youtube", videoId, url} | {platform: "tiktok", videoId: null, url} | null`
  - `parseUrlList(text: string) -> {items: Array<{platform, videoId, url}>, invalid: Array<{url, reason}>}` (dedupe: YouTube por `videoId`, TikTok por URL sin query; `reason` = "No es un vídeo de YouTube o TikTok.")
  - `formatTimestamp(sec: number) -> string` (`mm:ss` o `hh:mm:ss`)
  - `groupSegments(segments, maxSeconds = 20) -> Array<{start, text}>`
  - `toMarkdown(result: TranscriptResult) -> string`
  - `buildFilename(result, used: Set<string>) -> string` (añade al `Set`)
  - `buildZip(files: Array<{name, content}>) -> Blob`

- [ ] **Step 1: Tests**

```js
test("dedupes same YouTube video in different forms", () => {
  const { items, invalid } = parseUrlList(
    "https://youtu.be/dQw4w9WgXcQ\n  https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5\n\nhttps://www.youtube.com/playlist?list=PL1\nhttps://www.tiktok.com/@u");
  expect(items).toHaveLength(1);
  expect(invalid.map((i) => i.url)).toEqual(["https://www.youtube.com/playlist?list=PL1", "https://www.tiktok.com/@u"]);
});
test("groups segments into blocks of at most 20s", () => {
  const segs = [0, 5, 12, 19.9, 20, 31].map((s) => ({ start: s, duration: 2, text: `t${s}` }));
  expect(groupSegments(segs)).toEqual([
    { start: 0, text: "t0 t5 t12 t19.9" }, { start: 20, text: "t20 t31" }]);
});
test("markdown header and blocks", () => {
  const md = toMarkdown({ platform: "youtube", videoId: "x", url: "https://youtu.be/x", title: "Hola", author: "Canal",
    durationSeconds: 754, language: "es", source: "whisper", segments: [{ start: 65, duration: 2, text: "uno" }] });
  expect(md).toBe("# Hola\n\n- Plataforma: YouTube\n- Autor: Canal\n- URL: https://youtu.be/x\n- Duración: 12:34\n- Idioma: es\n- Fuente: voz a texto (Whisper)\n\n## Transcripción\n\n[01:05] uno\n");
});
test("filenames: illegal chars, emoji kept, duplicates, empty title", () => {
  const used = new Set();
  const r = (title, platform = "youtube", videoId = "abc") => ({ title, platform, videoId });
  expect(buildFilename(r('Qué: "pasa"? / 🔥'), used)).toBe("Qué pasa 🔥 - YouTube.md");
  expect(buildFilename(r('Qué: "pasa"? / 🔥'), used)).toBe("Qué pasa 🔥 (2) - YouTube.md");
  expect(buildFilename(r("", "tiktok", "7300"), used)).toBe("7300 - TikTok.md");
  expect(buildFilename(r("a".repeat(300)), used).length).toBeLessThanOrEqual(120 + " - YouTube.md".length);
});
test("zip contains files", async () => { /* unzipSync(new Uint8Array(await blob.arrayBuffer())) tiene las claves */ });
```

- [ ] **Step 2: Run** `npm test` → FAIL. **Step 3: Implementar** (sanitizado: quitar `\ / : * ? " < > |` y caracteres de control, colapsar espacios, quitar puntos/espacios finales, cortar a 120; vacío → `videoId` → `"video"`. Líneas omitidas en la cabecera si el dato es `null`.) **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(frontend): url parsing, markdown, filenames and zip`.

---

### Task 9: Frontend — cliente del Worker y cola del lote

**Files:**
- Create: `src/lib/api.js`, `src/lib/batch.js`
- Test: `src/lib/batch.test.js`

**Interfaces:**
- Consumes: `parseUrlList` (Task 8).
- Produces:
  - `createApi({ workerUrl, accessCode, fetchImpl = fetch }) -> { submitJob(url) -> Promise<JobStatus>, getJob(jobId) -> Promise<JobStatus> }`. HTTP 401 → `Error("Código de acceso incorrecto.")` con `code = "AUTH"`; 404 en `getJob` → `JobStatus` `error` con el `detail`; error de red → `Error("No se pudo conectar con el servicio.")`.
  - `runBatch(items, api, { concurrency = 3, pollMs = 4000, onUpdate, signal }) -> Promise<void>`; cada item pasa por `queued → submitting → (waiting con position | running) → done | error`, `onUpdate(index, {state, position, result, error})`. Un fallo no detiene los demás; `AUTH` sí detiene el lote entero.

- [ ] **Step 1: Tests** con API falsa y `vi.useFakeTimers()`:
  - subtítulo inmediato (`submitJob` → `done`) → item `done` sin llamar a `getJob`.
  - trabajo en cola → sondea `getJob` cada 4000 ms → `done`.
  - `getJob` devuelve `error` "El trabajo se perdió (el servidor se reinició)." → item `error` y no vuelve a llamar a `getJob`.
  - `submitJob` devuelve `server_down` para TikTok y `done` para YouTube → uno `error`, otro `done`.
  - nunca hay más de 3 `submitJob` en vuelo a la vez.
  - `AUTH` en el primero → todos los pendientes acaban en `error` "Código de acceso incorrecto.".
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(frontend): worker client and batch runner`.

---

### Task 10: Frontend — pantalla de lotes

**Files:**
- Create: `src/components/AccessCodeGate.jsx`, `src/components/BatchForm.jsx`, `src/components/BatchList.jsx`
- Modify: `src/App.jsx`

**Interfaces:**
- Consumes: `parseUrlList`, `createApi`, `runBatch`, `toMarkdown`, `buildFilename`, `buildZip`.
- `VITE_WORKER_URL` por defecto `https://video-transcript-worker.questi0ns-x.workers.dev`. Código de acceso en `localStorage` clave `vtt.accessCode`, con botón "cambiar código".

- [ ] **Step 1: Implementar** manteniendo el estilo actual (`BackgroundBeams`, `TextGenerateEffect`, `ShimmerButton`, colores `#0a0a0f/#f5a623`). Textos: título "Pega tus enlaces de YouTube y TikTok." / "Descarga todas las transcripciones."; textarea placeholder "Una URL por línea"; botón "transcribir"; estados por fila: "en cola", "buscando subtítulos", "en cola del servidor (#N)", "transcribiendo con IA", "hecho", error con motivo; botón "descargar zip (N)" activo en cuanto hay ≥1 hecho; zip `transcripciones-AAAA-MM-DD.zip` con `_errores.txt` (`url — motivo` por línea) si hay errores.
- [ ] **Step 2: Verificar** `npm run lint && npm test && npm run build` → sin errores.
- [ ] **Step 3: Commit** `feat(frontend): batch transcription screen`.

---

### Task 11: Prueba de punta a punta en local + README

**Files:**
- Modify: `README.md`, `worker/README.md`; Create: `server/README.md`, `worker/.dev.vars.example`, `server/.env.example`

- [ ] **Step 1: Arrancar los tres** (Windows, `ffmpeg` en PATH): `cd server && uv run uvicorn app.main:app --port 8787` (con `SERVER_SECRET=s`); `cd worker && uv run pywrangler dev --port 8788`; `VITE_WORKER_URL=http://localhost:8788 npm run dev`.
- [ ] **Step 2: Lote de prueba** con: 1 YouTube con subtítulos, 1 YouTube sin subtítulos, 2 TikTok, 1 duplicado, 1 playlist. Expected: 4 `done` (uno con fuente "voz a texto (Whisper)"), playlist en errores, zip con 4 `.md` + `_errores.txt`, nombres según la regla.
- [ ] **Step 3: Apagar el servidor y repetir** con 1 YouTube con subtítulos + 1 TikTok → YouTube `done`, TikTok "El servidor de transcripción está apagado o no responde.", zip descargable.
- [ ] **Step 4: README** (es): cómo arrancar en local, variables (`ACCESS_CODE`, `SERVER_SECRET`, `SERVER_URL`, `WORKER_URL`, `COOKIES_FILE`, `WHISPER_*`, `MAX_DURATION_MIN`), cómo cambiar el código de acceso, cómo renovar cookies.
- [ ] **Step 5: Commit** `docs: local setup and end-to-end check`.

---

### Task 12: Despliegue en el VPS y en Cloudflare/GitHub

**Files:**
- Create: `server/deploy/install.sh`, `server/deploy/vtt-server.service`, `server/deploy/vtt-tunnel.service`, `server/deploy/vtt-register.service`

- [ ] **Step 1: `install.sh`** (Debian 12, idempotente; **no** tocar Node, Docker ni nginx del sistema, el VPS aloja otros servicios): instala `ffmpeg`, `uv`, Deno (en `/opt/deno`, en el `PATH` del servicio) y `cloudflared` (paquete .deb oficial); crea usuario `vtt`; copia el repo a `/opt/video-transcript-tool`; `uv sync` en `server/`; caché de modelos de Whisper en `/opt/video-transcript-tool/.models`; copia las unidades a `/etc/systemd/system`; `systemctl enable --now`. Lee secretos de `/etc/vtt.env` (no versionado). Las unidades llevan `MemoryMax=2G` y `Nice=10` para no ahogar al resto del VPS.
- [ ] **Step 2: Unidades:** `vtt-server` → `uvicorn app.main:app --host 127.0.0.1 --port 8787`; `vtt-tunnel` → `cloudflared tunnel --url http://127.0.0.1:8787 --metrics 127.0.0.1:20241`; `vtt-register` → `python -m app.register`, `After=vtt-tunnel.service`. Las tres con `Restart=always` y `EnvironmentFile=/etc/vtt.env`.
- [ ] **Step 3: Worker:** `wrangler secret put ACCESS_CODE` y `SERVER_SECRET` (mismo valor que en `/etc/vtt.env`), `uv run pywrangler deploy`.
- [ ] **Step 4: GitHub:** crear `questi0ns-x/video-transcript-tool`, secreto `VITE_WORKER_URL`, Pages con "GitHub Actions", push a `main` (pedir confirmación antes de crear el repo y hacer push).
- [ ] **Step 5: Verificar en producción:** `systemctl status vtt-*` activos; `journalctl -u vtt-register` muestra "registrado https://….trycloudflare.com"; repetir el lote de Task 11 Step 2 desde la web pública; `systemctl restart vtt-tunnel` y comprobar que en ≤ 1 min se vuelve a registrar y un TikTok nuevo funciona.
- [ ] **Step 6: Commit** `chore(deploy): VPS install script and systemd units`.
