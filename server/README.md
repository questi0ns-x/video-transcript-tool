# Servidor de transcripción

FastAPI + `yt-dlp` + `faster-whisper`. Recibe trabajos del Worker, los
procesa de uno en uno y guarda el resultado en memoria un rato
(`JOB_TTL_MIN`).

Por cada vídeo: saca los metadatos, usa los subtítulos si existen (en
YouTube, solo los del idioma original, no las traducciones automáticas) y,
si no hay, descarga el audio y lo transcribe con Whisper. El audio se
borra al terminar.

## Endpoints (cabecera `X-Server-Secret` obligatoria)

- `POST /jobs` `{"url": "..."}` → `{jobId, status, position, result, error}`
- `GET /jobs/{jobId}` → mismo formato, o 404 si no existe / caducó
- `GET /health` (abierto)

## Variables de entorno

| Variable | Por defecto | Qué hace |
|---|---|---|
| `SERVER_SECRET` | — (obligatoria) | Secreto compartido con el Worker |
| `WORKER_URL` | — | URL del Worker (lo usa `app.register`) |
| `WHISPER_MODEL` | `small` | Modelo de Whisper |
| `WHISPER_COMPUTE` | `int8` | Precisión en CPU |
| `WHISPER_THREADS` | `3` | Hilos de CPU para Whisper |
| `MAX_DURATION_MIN` | `90` | Vídeos más largos se rechazan |
| `JOB_TTL_MIN` | `60` | Minutos que se guarda un resultado |
| `COOKIES_FILE` | — | Cookies de YouTube (solo si hace falta, ver abajo) |
| `TUNNEL_METRICS_URL` | `http://127.0.0.1:20241` | Métricas de `cloudflared` |

> **Más rápido, algo menos preciso:** con `WHISPER_MODEL=base` y más
> `WHISPER_THREADS` (p. ej. tantos como núcleos libres) Whisper tarda bastante
> menos, a cambio de cometer algún error más en la transcripción. El valor
> por defecto sigue siendo `small`.

## Arrancar

```bash
uv sync
SERVER_SECRET=... uv run uvicorn app.main:build --factory --host 127.0.0.1 --port 8787
```

Para YouTube hace falta [Deno](https://deno.com) en el `PATH` (yt-dlp lo
usa para los retos JavaScript de YouTube).

## Túnel y registro

El servidor no tiene dominio propio: `cloudflared` abre un túnel rápido
gratuito (`*.trycloudflare.com`) cuya URL cambia al reiniciarse.
`python -m app.register` lee esa URL de las métricas de `cloudflared` y
se la manda al Worker (`POST /register`) cada vez que cambia (y cada ~10
min por si acaso). En el VPS todo esto lo montan los servicios de
`deploy/` (ver `deploy/install.sh`).

## Por qué un vídeo con subtítulos acabó en Whisper

Los subtítulos se bajan con la misma sesión de yt-dlp (mismas cookies y
cabeceras). Si YouTube responde 429 o 5xx, o falla la red, se reintenta 2
veces (esperando 5 s y 15 s) antes de pasar a Whisper. El motivo queda en
`result.whisperReason` y en el registro (`journalctl -u vtt-server`), con
líneas que empiezan por `subtitles:` y una final `whisper fallback for <id>:
reason=...`:

- `subtitles: no track for <id>; subtitles=[...] automatic_captions=[...]`
  → yt-dlp no trajo ninguna pista utilizable.
- `subtitles: download failed for <id> (... host=... status=429 attempt 1/3)`
  → YouTube rechazó la descarga del .vtt.
- `subtitles: empty vtt for <id> (...)` → el .vtt llegó vacío.

Nunca se registra la URL firmada, solo el host.

## Si YouTube empieza a bloquear ("confirm you're not a bot")

Hoy funciona sin nada más. Si empieza a fallar:

1. Exporta cookies de una cuenta de Google **secundaria** (nunca la
   principal) con la extensión "Get cookies.txt LOCALLY" estando en
   youtube.com.
2. Cópialas al VPS (p. ej. `/etc/vtt-cookies.txt`, permisos 600, dueño
   `vtt`) y pon `COOKIES_FILE=/etc/vtt-cookies.txt` en `/etc/vtt.env`.
3. `systemctl restart vtt-server`.

Las cookies caducan; si vuelve el error, repite el proceso.
