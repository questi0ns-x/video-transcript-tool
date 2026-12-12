# video-transcript-worker

Worker de Cloudflare (Python, FastAPI sobre `workers-py`) para
[video-transcript-tool](../README.md).

- `POST /jobs` `{"url"}` — si es YouTube intenta los subtítulos aquí
  mismo (`youtube-transcript-api`, caché KV 6 h). Si no hay, YouTube
  bloquea o es TikTok, crea un trabajo en el servidor propio.
- `GET /jobs/{id}` — estado del trabajo en el servidor.
- `POST /register` `{"url"}` — el servidor registra la URL de su túnel
  (cabecera `X-Server-Secret`). Se guarda en KV (`server_url`).
- `GET /transcript?video_id=...` — subtítulos de YouTube.
- `GET /health`.

Todo salvo `/health` y `/register` exige la cabecera `X-Access-Code` (web) o
`Authorization: Bearer <API_KEY>` (API, ver [docs/API.md](../docs/API.md)).
Los trabajos terminados incluyen `markdown` y `filename`; `?format=md` devuelve
solo el `.md`.
La lógica pura está en `src/logic.py` (con tests en `tests/`).

## Secretos y variables

| Nombre | Qué es |
|---|---|
| `ACCESS_CODE` | Código que escriben los socios en la web |
| `SERVER_SECRET` | Secreto compartido con el servidor |
| `API_KEY` | Clave para usar la API desde otras herramientas |
| `SERVER_URL` | Solo en local: URL fija del servidor (en producción va en KV) |
| `WEBSHARE_USERNAME` / `WEBSHARE_PASSWORD` | Opcional: proxy para que YouTube bloquee menos los subtítulos |

```bash
npx wrangler secret put ACCESS_CODE
npx wrangler secret put SERVER_SECRET
```

## KV

```bash
npx wrangler kv namespace create TRANSCRIPT_CACHE
```

Pon el `id` en `wrangler.jsonc` (sustituye `REPLACE_WITH_NEW_KV_ID`).

## Local

`pywrangler dev` no funciona en Windows; usa `uv run python dev_server.py`
(mismo código, KV en memoria, variables de `.dev.vars`). Copia
`.dev.vars.example` a `.dev.vars`.

## Deploy

Desde Linux/macOS (o el VPS):

```bash
uv sync
export CLOUDFLARE_API_TOKEN=...   # permiso "Workers Scripts: Edit" + "Workers KV Storage: Edit"
uv run pywrangler deploy
```

CORS está abierto a cualquier origen (la autenticación va por cabecera).
