"""
Cloudflare Python Worker de video-transcript-tool.

- POST /jobs        crea un trabajo: subtitulos de YouTube aqui mismo o,
                    si no hay / YouTube bloquea / es TikTok, en el servidor.
- GET  /jobs/{id}   estado de un trabajo del servidor.
- POST /register    el servidor registra la URL de su tunel (KV).
- GET  /transcript  subtitulos de YouTube (compatibilidad).
- GET  /health

Todos salvo /health y /register exigen la cabecera X-Access-Code.
"""

import json
import time
import os

import requests
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from urllib.parse import quote
from pydantic import BaseModel
from workers import asgi
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    IpBlocked,
    NoTranscriptFound,
    RequestBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    VideoUnplayable,
)
from youtube_transcript_api.proxies import WebshareProxyConfig

from logic import (
    JOB_ID_RE,
    JOB_LOST_MESSAGE,
    SERVER_DOWN_MESSAGE,
    access_ok,
    classify_url,
    done_status,
    server_down_status,
    with_markdown,
    youtube_result,
)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    # Abierto: la API se usa desde otras webs/herramientas. La autenticacion
    # va por cabecera (no cookies), asi que CORS no protege nada aqui.
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
CACHE_TTL_SECONDS = 6 * 60 * 60
SERVER_URL_KEY = "server_url"
SERVER_TIMEOUT = 15


def env_get(env, name: str):
    value = getattr(env, name, None) if env is not None else None
    return value or os.environ.get(name)


def kv_of(env):
    return getattr(env, "TRANSCRIPT_CACHE", None) if env is not None else None


async def require_access(
    request: Request,
    x_access_code: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
):
    """Web: cabecera X-Access-Code. API: Authorization: Bearer <API_KEY>."""
    env = request.scope.get("env")
    if access_ok(x_access_code, env_get(env, "ACCESS_CODE")):
        return
    if authorization and authorization.startswith("Bearer "):
        if access_ok(authorization[len("Bearer "):].strip(), env_get(env, "API_KEY")):
            return
    raise HTTPException(status_code=401, detail="Código de acceso incorrecto.")


def respond(status: dict, fmt: str | None):
    """JSON con markdown/filename; con ?format=md, el .md directamente."""
    status = with_markdown(status)
    if fmt != "md":
        return status
    if status["status"] != "done":
        return JSONResponse(status, status_code=202 if status["status"] in ("queued", "running") else 422)
    return Response(
        status["markdown"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(status['filename'])}"},
    )


# ---------- YouTube (subtitulos en el propio Worker) ----------


def get_proxy_config(env):
    username = env_get(env, "WEBSHARE_USERNAME")
    password = env_get(env, "WEBSHARE_PASSWORD")
    if username and password:
        return WebshareProxyConfig(proxy_username=username, proxy_password=password)
    return None


def fetch_youtube_oembed(video_id: str) -> dict:
    try:
        resp = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            headers={"User-Agent": USER_AGENT},
            timeout=8,
        )
        resp.raise_for_status()
        data = resp.json()
        return {"title": data.get("title"), "author": data.get("author_name")}
    except Exception:
        return {"title": None, "author": None}


async def cache_get(env, key: str):
    kv = kv_of(env)
    if kv is None:
        return None
    try:
        raw = await kv.get(key)
        return json.loads(raw) if raw else None
    except Exception as e:
        print(f"[cache] get error: {e!r}")
        return None


async def cache_put(env, key: str, data: dict):
    kv = kv_of(env)
    if kv is None:
        return
    try:
        await kv.put(key, json.dumps(data), expirationTtl=CACHE_TTL_SECONDS)
    except Exception as e:
        print(f"[cache] put error: {e!r}")


def choose_transcript(transcript_list, lang):
    if lang:
        for t in transcript_list:
            if t.language_code == lang:
                return t
    for finder in (transcript_list.find_manually_created_transcript, transcript_list.find_generated_transcript):
        try:
            return finder(["es", "en"])
        except Exception:
            pass
    for t in transcript_list:
        return t
    return None


async def youtube_captions(env, video_id: str, url: str, lang: str | None = None) -> dict:
    """TranscriptResult desde subtitulos publicos, o HTTPException."""
    key = f"v2:transcript:{video_id}:{lang or 'auto'}"
    cached = await cache_get(env, key)
    if cached:
        return {**cached, "url": url}
    try:
        api = YouTubeTranscriptApi(proxy_config=get_proxy_config(env))
        chosen = choose_transcript(api.list(video_id), lang)
        if chosen is None:
            raise HTTPException(status_code=404, detail="No hay subtitulos publicos.")
        segments = [
            {"start": s.start, "duration": s.duration, "text": s.text.replace("\n", " ").strip()}
            for s in chosen.fetch()
            if s.text and s.text.strip()
        ]
    except (TranscriptsDisabled, NoTranscriptFound):
        raise HTTPException(status_code=404, detail="Este video no tiene subtitulos publicos.")
    except VideoUnavailable:
        raise HTTPException(status_code=404, detail="El video no existe o fue eliminado.")
    except VideoUnplayable as e:
        raise HTTPException(status_code=403, detail=f"El video no es reproducible: {e}")
    except (RequestBlocked, IpBlocked):
        raise HTTPException(status_code=503, detail="YouTube bloqueo la peticion.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error inesperado: {e}")
    if not segments:
        raise HTTPException(status_code=404, detail="Los subtitulos estan vacios.")
    result = youtube_result(
        video_id, url, fetch_youtube_oembed(video_id), chosen.language_code, chosen.is_generated, segments
    )
    await cache_put(env, key, result)
    return result


# ---------- Servidor propio ----------


_server_url_cache = {"value": None, "at": 0.0}
SERVER_URL_CACHE_SECONDS = 30


async def server_url(env) -> str | None:
    override = env_get(env, "SERVER_URL")
    if override:
        return override.rstrip("/")
    # Cache por instancia para no gastar una lectura de KV en cada sondeo.
    now = time.monotonic()
    if _server_url_cache["value"] and now - _server_url_cache["at"] < SERVER_URL_CACHE_SECONDS:
        return _server_url_cache["value"]
    kv = kv_of(env)
    if kv is None:
        return None
    try:
        value = await kv.get(SERVER_URL_KEY)
    except Exception:
        return None
    value = value.rstrip("/") if value else None
    _server_url_cache.update(value=value, at=now)
    return value


def server_headers(env) -> dict:
    return {"X-Server-Secret": env_get(env, "SERVER_SECRET") or ""}


async def server_create_job(env, url: str) -> dict:
    base = await server_url(env)
    if not base:
        return server_down_status()
    try:
        resp = requests.post(f"{base}/jobs", json={"url": url}, headers=server_headers(env), timeout=SERVER_TIMEOUT)
    except requests.RequestException:
        return server_down_status()
    if resp.status_code != 200:
        print(f"[server] POST /jobs -> {resp.status_code}")
        return server_down_status()
    return resp.json()


# ---------- Endpoints ----------


class JobRequest(BaseModel):
    url: str


class RegisterRequest(BaseModel):
    url: str


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/jobs", dependencies=[Depends(require_access)])
async def create_job(req: JobRequest, request: Request, format: str | None = Query(None)):
    env = request.scope.get("env")
    url = req.url.strip()
    kind = classify_url(url)
    if kind is None:
        raise HTTPException(status_code=400, detail="No es un vídeo de YouTube o TikTok.")
    platform, video_id = kind
    if platform == "youtube":
        try:
            return respond(done_status(await youtube_captions(env, video_id, url)), format)
        except HTTPException as e:
            print(f"[jobs] captions failed ({e.status_code}), forwarding to server")
    return respond(await server_create_job(env, url), format)


@app.get("/jobs/{job_id}", dependencies=[Depends(require_access)])
async def get_job(job_id: str, request: Request, format: str | None = Query(None)):
    env = request.scope.get("env")
    if not JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Identificador de trabajo no válido.")
    # Un servidor inalcanzable aqui es casi siempre temporal (reinicio,
    # cambio de URL del tunel): 503 para que la web reintente en vez de dar
    # por perdido un trabajo que puede seguir en marcha.
    unavailable = HTTPException(status_code=503, detail=SERVER_DOWN_MESSAGE)
    base = await server_url(env)
    if not base:
        raise unavailable
    try:
        resp = requests.get(f"{base}/jobs/{job_id}", headers=server_headers(env), timeout=SERVER_TIMEOUT)
    except requests.RequestException:
        raise unavailable
    if resp.status_code == 404:
        raise HTTPException(status_code=404, detail=JOB_LOST_MESSAGE)
    if resp.status_code != 200:
        raise unavailable
    return respond(resp.json(), format)


@app.post("/register")
async def register(req: RegisterRequest, request: Request, x_server_secret: str | None = Header(default=None)):
    env = request.scope.get("env")
    if not access_ok(x_server_secret, env_get(env, "SERVER_SECRET")):
        raise HTTPException(status_code=401, detail="Secreto incorrecto.")
    if not req.url.startswith("https://"):
        raise HTTPException(status_code=400, detail="La URL debe ser https.")
    kv = kv_of(env)
    if kv is None:
        raise HTTPException(status_code=500, detail="KV no configurado.")
    await kv.put(SERVER_URL_KEY, req.url)
    _server_url_cache.update(value=req.url.rstrip("/"), at=time.monotonic())
    return {"status": "ok", "url": req.url}


@app.get("/transcript", dependencies=[Depends(require_access)])
async def transcript(request: Request, video_id: str = Query(..., min_length=11, max_length=11), lang: str = Query(None)):
    env = request.scope.get("env")
    return await youtube_captions(env, video_id, f"https://www.youtube.com/watch?v={video_id}", lang)


Default = asgi.entrypoint(app)
