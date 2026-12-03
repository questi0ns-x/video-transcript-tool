# Herramienta de transcripts por lotes (YouTube + TikTok): diseño

Fecha: 2026-12-03
Base: repo `yt-transcript-tool` (frontend React/Vite en GitHub Pages +
Worker Python en Cloudflare).

## 1. Intención y porqué

El usuario y unos pocos socios sacan el texto de vídeos de YouTube y
TikTok para dárselo a otra IA como material de aprendizaje. Hoy la
herramienta solo hace YouTube, vídeo a vídeo, y falla cuando el vídeo no
tiene subtítulos públicos (o YouTube bloquea al Worker). En ese caso
tienen que irse a otra herramienta. El objetivo es que **cualquier
vídeo** de la lista acabe transcrito, sin salir de la herramienta y sin
pagar nada.

Uso típico: pegar una lista de URLs, esperar y descargar un `.zip` con
un `.md` por vídeo, con marcas de tiempo, listo para pasar a la otra IA.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- Pegar una lista de URLs de YouTube y TikTok (mezcladas), una por línea.
- Transcribir cada vídeo: primero con subtítulos existentes; si no hay o
  están bloqueados, con voz a texto (Whisper) en un servidor propio.
- Descargar un `.zip` con un archivo por vídeo, con nombre
  `<Título del vídeo> - YouTube.md` o `<Título del vídeo> - TikTok.md`.
- Cada archivo lleva marcas de tiempo para que la IA sepa qué se dice
  en cada momento.
- Coste cero: GitHub Pages, Cloudflare Workers (plan gratis) y un
  servidor propio del usuario.
- Primero todo funcionando en local; después se pasa el servidor a la
  máquina del usuario.

**No-objetivos (esta versión)**
- Expandir playlists, canales o perfiles de TikTok a sus vídeos (solo
  URLs de vídeos individuales).
- Instagram u otras plataformas.
- Cuentas de usuario, historial o guardar transcripts en un servidor.
- Traducir. El texto sale en el idioma del vídeo.

**Anti-objetivos (sería un fracaso aunque "funcione")**
- Depender de un servicio de pago o con cuota que se agote.
- Que un vídeo fallido tire el lote entero o haga perder los que ya se
  transcribieron.
- Que cualquiera de internet pueda usar el servidor del usuario para
  transcribir (gasta su máquina).

## 3. Restricciones

- Todo gratis. El frontend sigue en GitHub Pages y el Worker en el plan
  gratis de Cloudflare.
- Los Workers de Python (Pyodide) no pueden ejecutar `yt-dlp` ni
  `ffmpeg`, y YouTube bloquea a menudo las IP de Cloudflare. Por eso la
  descarga de audio y Whisper viven en el servidor propio, no en el
  Worker.
- El servidor del usuario es un **VPS con Debian 12** (x86_64), con IP
  pública de centro de datos. No hay dominio propio en Cloudflare (solo
  el subdominio `workers.dev`). YouTube suele pedir "confirma que no
  eres un bot" a IPs de centro de datos, así que `yt-dlp` en el VPS
  necesita mitigación (ver §7). Probablemente no tiene GPU: el modelo
  de Whisper tiene que ser configurable y el valor por defecto
  pensado para CPU.
- Los Workers de Cloudflare no pueden llamar a una IP directamente
  (exigen un nombre de host), así que el servidor se expone con un
  Cloudflare Tunnel.
- La transcripción por Whisper de un vídeo largo puede tardar minutos;
  ninguna petición HTTP puede quedarse esperando todo ese tiempo.

## 4. Enfoques considerados

| Enfoque | Qué es | Por qué no / por qué sí |
|---|---|---|
| A. Worker + Supadata | Servicio externo que transcribe por URL | Descartado: de pago fuera de una cuota pequeña. |
| B. Solo Cloudflare (Workers AI Whisper) | El Worker baja el audio y usa Whisper de Cloudflare | Descartado: YouTube bloquea la descarga desde Cloudflare; no resolvería justo los vídeos que fallan hoy. |
| C. Programa local en cada PC | `yt-dlp` + Whisper en el PC de cada socio | Descartado: cada socio tiene que instalarlo; deja de ser una web compartida. |
| **D. Worker + servidor propio** | El Worker hace lo rápido y gratis; el servidor (vía Cloudflare Tunnel) hace lo difícil con `yt-dlp` + `faster-whisper` | **Elegido por el usuario.** Gratis y sin cuotas. El servidor resultó ser un VPS (no una máquina en casa), así que YouTube necesita mitigación de bloqueos (§7). |

## 5. Arquitectura (decidida)

```
Navegador (GitHub Pages)
   │  lista de URLs, cola, zip
   ▼
Worker Cloudflare (Python, FastAPI)
   │  1) subtítulos de YouTube (youtube-transcript-api), como hoy
   │  2) si no hay / bloqueado / TikTok → reenvía al servidor
   ▼  (Cloudflare Tunnel + secreto compartido)
Servidor propio (Python, FastAPI)
      yt-dlp: metadatos + subtítulos si existen
      si no hay subtítulos: yt-dlp baja el audio → faster-whisper
```

### 5.1 Frontend (GitHub Pages)

- Sustituye la pantalla de un solo vídeo por una de lotes: un textarea
  (una URL por línea), botón "transcribir" y una lista con el estado de
  cada vídeo: en cola, buscando subtítulos, transcribiendo con IA (con
  posición en la cola del servidor si la hay), hecho o error (con motivo).
- Limpia la lista antes de empezar: quita líneas vacías y duplicados y
  marca como error las URLs que no sean de YouTube o TikTok, sin
  llamar al backend.
- Pide al Worker los subtítulos de varios vídeos a la vez (unos 3 en
  paralelo). Los trabajos de Whisper los encola el servidor, que los
  procesa de uno en uno.
- El zip se genera en el navegador (librería tipo `fflate` o `JSZip`).
  El botón de descargar está disponible en cuanto hay al menos un vídeo
  terminado, aunque otros sigan en marcha o hayan fallado.
- Si hay errores, el zip incluye `_errores.txt` con cada URL fallida y
  su motivo.
- Se mantiene el estilo visual actual (colores, componentes).
- El proveedor de TikTok (`src/providers/tiktok.js`) deja de ser un
  stub. Instagram se quita del registro.

### 5.2 Worker (Cloudflare)

- `GET /transcript` para YouTube se mantiene (subtítulos + caché KV).
- Endpoints nuevos para el flujo de lote:
  - `POST /jobs` con `{ url }`: si es YouTube, intenta primero los
    subtítulos en el propio Worker. Si los obtiene, responde con el
    transcript ya hecho. Si no (sin subtítulos, bloqueo 503, o es
    TikTok), crea un trabajo en el servidor y responde con su `jobId`.
  - `GET /jobs/{jobId}`: reenvía al servidor y devuelve el estado
    (`queued` con posición, `running`, `done` con transcript, `error`
    con motivo).
- El Worker llama al servidor con un secreto compartido en una cabecera
  (`SERVER_SECRET`, secreto del Worker). La URL del servidor no es fija
  (ver 5.3, túnel rápido): el Worker la lee de KV, donde la deja el
  propio servidor al arrancar mediante `POST /register` (protegido con
  el mismo secreto). En local, `SERVER_URL` como variable sobrescribe
  lo que haya en KV.
- Si el servidor no responde, el error para ese vídeo dice claramente
  "el servidor de transcripción está apagado"; los vídeos de YouTube con
  subtítulos siguen funcionando sin servidor.

### 5.3 Servidor propio (nuevo, carpeta `server/`)

- Python + FastAPI, con `yt-dlp` y `faster-whisper`. Requiere `ffmpeg`
  instalado en la máquina.
- Despliegue en el VPS Debian 12: servicio `systemd` para la API y otro
  para `cloudflared` en modo túnel rápido (`trycloudflare.com`, gratis,
  sin dominio ni cuenta). Al arrancar (y si el túnel cambia de URL) el
  servidor registra su URL pública en el Worker con `POST /register`.
- La API solo escucha en `127.0.0.1`; al exterior solo se llega por el
  túnel.
- `POST /jobs` (crea trabajo y devuelve `jobId`) y `GET /jobs/{jobId}`
  (estado). Rechaza cualquier petición sin el secreto correcto.
- Cola en memoria, un trabajo a la vez. Los trabajos terminados se
  guardan un tiempo limitado en memoria y luego se borran. Si el
  servidor se reinicia, se pierden los trabajos en curso y el frontend
  lo muestra como error de ese vídeo.
- Por cada trabajo:
  1. `yt-dlp` saca los metadatos (título, autor, duración, idioma).
  2. Si el vídeo tiene subtítulos (manuales o automáticos), los usa.
  3. Si no, baja solo el audio y lo transcribe con `faster-whisper`,
     detectando el idioma automáticamente. Borra el audio al terminar.
- Modelo de Whisper, dispositivo (CPU/GPU) y duración máxima de vídeo
  configurables por variables de entorno.
- Devuelve el mismo formato de datos que hoy devuelve el Worker
  (`platform`, `videoId`, `title`, `author`, `language`, `source`,
  `transcript: [{start, duration, text}]`, …) para que el frontend trate
  igual las dos vías.

### 5.4 Formato de cada archivo `.md`

```
# <Título del vídeo>

- Plataforma: YouTube
- Autor: <canal o cuenta>
- URL: <url original>
- Duración: 12:34
- Idioma: es
- Fuente: subtítulos del creador | subtítulos automáticos | voz a texto (Whisper)

## Transcripción

[00:00] Texto del bloque...
[00:17] Texto del bloque...
```

- Nombre del archivo: `<Título> - YouTube.md` o `<Título> - TikTok.md`.
  Se quitan los caracteres no válidos en Windows/macOS
  (`\ / : * ? " < > |`), se recorta a una longitud razonable y, si dos
  vídeos dan el mismo nombre, se añade ` (2)`, ` (3)`… Si un vídeo de
  TikTok no tiene título, se usa el principio de la descripción o el
  ID del vídeo.

## 6. Plan de pruebas en local (decidido: primero local)

Los tres componentes corren en la misma máquina:
- Frontend con `npm run dev` (`http://localhost:5173`).
- Worker con `uv run pywrangler dev`.
- Servidor con `uvicorn` en local, sin túnel. `SERVER_URL` apunta a
  `http://localhost:<puerto>`. La máquina de desarrollo es Windows:
  hace falta `ffmpeg` instalado y en el PATH.

Las pruebas en local (IP doméstica) no detectan los bloqueos de YouTube
en el VPS; por eso la prueba rápida de `yt-dlp` en el VPS (§7) se hace
al principio, no al final.

El README explica cómo arrancar los tres y, después, cómo pasar el
servidor a la máquina definitiva con Cloudflare Tunnel.

## 7. Decisiones tomadas por mí (revisables)

- **Formato `.md`** (el usuario aceptó `.md` o `.txt`).
- **Bloques de unos 15–20 s** en la transcripción, con la marca de
  tiempo al inicio de cada bloque. Los subtítulos automáticos de YouTube
  vienen en trozos de 2–3 s y en líneas sueltas se leen mal; Whisper ya
  da frases. Así la IA sigue sabiendo qué se dice en cada momento.
- **Idioma de los subtítulos:** se mantiene la preferencia actual
  (manuales en es/en, luego automáticos es/en, luego cualquiera). Con
  Whisper se detecta el idioma original.
- **Proyecto nuevo (decidido por el usuario):** repo nuevo en la cuenta
  `questi0ns-x` (nombre provisional `video-transcript-tool`), con su
  propio Worker y su propio namespace KV. El repo, el Worker
  `yt-transcript-worker` y la web actuales quedan intactos. Base de
  Vite, origen CORS y `wrangler.jsonc` se ajustan al nuevo nombre.
- **YouTube desde el VPS (mitigación de bloqueos):** `yt-dlp` con el
  plugin de PO Token (`bgutil-ytdlp-pot-provider`) y, opcionalmente, un
  archivo de cookies exportado de una cuenta de Google **secundaria**
  (nunca la principal: YouTube puede bloquearla). Ruta del archivo
  configurable; si no existe, se intenta sin cookies. El README explica
  cómo renovarlas. Antes de construir el resto se hace una prueba
  rápida de `yt-dlp` en el VPS con un vídeo de YouTube y uno de TikTok
  para confirmar que la descarga funciona desde esa IP.
- **Whisper por defecto en CPU:** modelo `small` con `int8`, duración
  máxima de vídeo 90 min (configurable), para que un vídeo largo no
  bloquee la cola durante horas.
- **TikTok va siempre al servidor.** `yt-dlp` saca sus subtítulos si
  existen y, si no, Whisper. Así no hay que mantener un scraper de
  TikTok en el Worker.
- **El servidor también rescata YouTube bloqueado:** si el Worker
  recibe un 503 de YouTube, el servidor lo reintenta con `yt-dlp` (con
  la mitigación de bloqueos de abajo).
- **Control de acceso:** un código de acceso compartido entre los
  socios, guardado como secreto del Worker (`ACCESS_CODE`). Se escribe
  una vez en la web (se guarda en el navegador) y el Worker lo exige en
  **todos** sus endpoints, no solo en los que llegan al servidor. Si se
  filtra, se cambia con `wrangler secret put ACCESS_CODE` y se reparte
  el nuevo. Evita que desconocidos gasten el servidor (anti-objetivo).
- **Proxy de Webshare:** se mantiene opcional, como hoy. Si hay
  credenciales, se usa; si no, el Worker sale directo. En ambos casos
  un bloqueo 503 acaba en el servidor, así que nada depende de él.
- Se elimina `worker/src/youtube.js`, que no se usa (el Worker es
  `main.py`).

## 8. Respuestas del usuario

- Sin dominio propio en Cloudflare → túnel rápido + autorregistro de la
  URL en el Worker (5.2, 5.3).
- Repo nuevo (§7).
- Servidor: VPS Debian 12 (§3, 5.3), 4 núcleos, 7,8 GB de RAM pero
  solo ~2,9 GB libres y swap en uso (la máquina ya corre otras cosas).
  Por eso Whisper por defecto: `small` + `int8` (~1 GB), 3 hilos de CPU,
  un trabajo a la vez. Modelos mayores (`medium`, `large`) no caben con
  holgura.

Diseño aprobado por el usuario el 2026-12-03.

**Prueba en el VPS (2026-12-03):** `yt-dlp` 2026.11.23 descarga metadatos,
subtítulos y audio de YouTube y TikTok **sin cookies ni PO token**.
Requisitos reales: Deno (el Node 20 del sistema es demasiado viejo para
los retos JS de YouTube y no se actualiza porque lo usan otros servicios)
y `yt-dlp[default,curl-cffi]` (suplantación de navegador para TikTok).
Cookies de cuenta secundaria y `bgutil` quedan como plan B documentado,
no instalados. Disco: solo ~6 GB libres (93 %); los audios temporales se
borran tras cada trabajo.

## 9. Lo que queda para quien lo construya

- La librería de zip y la de cola en el frontend.
- Qué modelo de Whisper usar por defecto (sugerencia: `small` en CPU,
  `large-v3-turbo` si hay GPU) y el tiempo que se guardan los trabajos
  terminados.
- Intervalo de sondeo del estado de cada trabajo y reintentos ante
  fallos de red puntuales.
- Estructura interna del código del servidor y tests.
