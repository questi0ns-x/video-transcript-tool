# video-transcript-tool

Pega una lista de vídeos de YouTube y TikTok y descarga un `.zip` con un
`.md` por vídeo (con marcas de tiempo), listo para pasárselo a otra IA.

- Nombre de cada archivo: `<Título> - YouTube.md` / `<Título> - TikTok.md`.
- Si un vídeo no tiene subtítulos, su audio se transcribe con Whisper en
  nuestro propio servidor. Todo es gratis.
- Los vídeos que fallan aparecen en `_errores.txt` dentro del zip.

## Cómo está montado

```
Navegador (GitHub Pages)  ──►  Worker de Cloudflare  ──►  Servidor propio (VPS)
lista, cola, zip               subtítulos de YouTube       yt-dlp + faster-whisper
                               reenvía el resto            vía túnel de Cloudflare
```

- `src/` — web (React + Vite). La lógica está en `src/lib/` con tests.
- `worker/` — Worker de Cloudflare (Python). Ver [`worker/README.md`](worker/README.md).
- `server/` — servidor de transcripción. Ver [`server/README.md`](server/README.md).

## Código de acceso

La web pide un código la primera vez (se guarda en el navegador). Es el
secreto `ACCESS_CODE` del Worker. Para cambiarlo (por ejemplo, si se
filtra):

```bash
cd worker && npx wrangler secret put ACCESS_CODE
```

y pasad el nuevo código a los socios; la web pedirá el nuevo al fallar.

## Probar todo en local (Windows)

Tres terminales:

```bash
# 1. Servidor (la primera vez descarga el modelo de Whisper, ~500 MB)
cd server && uv sync
SERVER_SECRET=s uv run uvicorn app.main:build --factory --host 127.0.0.1 --port 8787

# 2. Worker (copia worker/.dev.vars.example a worker/.dev.vars)
cd worker && uv sync && uv run python dev_server.py      # http://localhost:8788

# 3. Web
npm install
VITE_WORKER_URL=http://localhost:8788 npm run dev        # http://localhost:5173
```

`pywrangler dev` no funciona en Windows, por eso el Worker se arranca con
`dev_server.py` (mismo código sobre Python normal).

## Tests

```bash
npm test                          # web
cd server && uv run pytest        # servidor
cd worker && uv run pytest        # lógica del Worker
```

## Despliegue

- Web: push a `main` → GitHub Actions publica en GitHub Pages. Necesita el
  secreto de Actions `VITE_WORKER_URL` y Pages configurado con "GitHub
  Actions".
- Worker y servidor: ver sus README.

## API

Para usarla desde otra herramienta: [docs/API.md](docs/API.md).
