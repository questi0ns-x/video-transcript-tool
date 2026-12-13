import glob
import logging
import os
import tempfile
import threading
import time
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.networking.exceptions import HTTPError, RequestError

from .config import Settings
from .subtitles import parse_vtt, pick_track

PLATFORMS = {"Youtube": "youtube", "TikTok": "tiktok"}
# Esperas antes de cada reintento de la descarga del .vtt (429, 5xx o error de red).
SUBTITLE_RETRY_DELAYS = (5, 15)
MAX_LOGGED_KEYS = 30

log = logging.getLogger("vtt.extract")


class ExtractError(Exception):
    """Error con un mensaje apto para mostrar al usuario."""


_model = None
_model_lock = threading.Lock()


def whisper_transcriber(settings: Settings):
    def transcribe(path: str):
        global _model
        with _model_lock:
            if _model is None:
                from faster_whisper import WhisperModel

                _model = WhisperModel(
                    settings.whisper_model,
                    device="cpu",
                    compute_type=settings.whisper_compute,
                    cpu_threads=settings.whisper_threads,
                )
        segments, info = _model.transcribe(path, vad_filter=True)
        out = [
            {"start": round(s.start, 2), "duration": round(s.end - s.start, 2), "text": s.text.strip()}
            for s in segments
            if s.text.strip()
        ]
        return info.language, out

    return transcribe


def _friendly(err: Exception) -> ExtractError:
    msg = str(err)
    if "not a bot" in msg or "Sign in to confirm" in msg:
        return ExtractError("YouTube bloqueó al servidor; renueva las cookies.")
    if "Private video" in msg:
        return ExtractError("El vídeo es privado.")
    return ExtractError("No se pudo obtener el vídeo (¿existe y es público?).")


def _base_opts(settings: Settings, proxy: str | None = None) -> dict:
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True}
    if settings.cookies_file:
        opts["cookiefile"] = settings.cookies_file
    if proxy:
        opts["proxy"] = proxy
    return opts


def _routes(settings: Settings) -> list:
    """Rutas de red en orden: primero el proxy (si hay), y como guarda el acceso directo."""
    if settings.ytdlp_proxy:
        return [("proxy", settings.ytdlp_proxy), ("direct", None)]
    return [("direct", None)]


def _keys(d) -> list:
    keys = sorted(d or {})
    return keys[:MAX_LOGGED_KEYS] + ([f"...+{len(keys) - MAX_LOGGED_KEYS}"] if len(keys) > MAX_LOGGED_KEYS else [])


def _retryable(err: RequestError) -> bool:
    if isinstance(err, HTTPError):
        return err.status == 429 or 500 <= err.status < 600
    return True  # error de red / timeout


def _fetch_subtitles(ydl, info, sleep, route="direct"):
    """Devuelve (lang, source, segments, whisper_reason). Usa la sesion de yt-dlp (cookies y cabeceras)."""
    vid = info.get("id")
    track = pick_track(info)
    if not track:
        log.warning(
            "subtitles: no track for %s; subtitles=%s automatic_captions=%s",
            vid, _keys(info.get("subtitles")), _keys(info.get("automatic_captions")),
        )
        return None, None, [], "no_subtitles"

    lang, source, sub_url = track
    host = urlsplit(sub_url).hostname  # nunca la URL firmada completa
    attempts = len(SUBTITLE_RETRY_DELAYS) + 1
    for attempt in range(1, attempts + 1):
        try:
            text = ydl.urlopen(sub_url).read().decode("utf-8", errors="replace")
            break
        except RequestError as e:
            status = e.status if isinstance(e, HTTPError) else type(e).__name__
            log.warning(
                "subtitles: download failed for %s (lang=%s source=%s host=%s status=%s attempt %d/%d route=%s)",
                vid, lang, source, host, status, attempt, attempts, route,
            )
            if attempt == attempts or not _retryable(e):
                return lang, source, [], f"subtitle_download_failed:{status}"
            sleep(SUBTITLE_RETRY_DELAYS[attempt - 1])

    segments = parse_vtt(text)
    if not segments:
        log.warning("subtitles: empty vtt for %s (lang=%s source=%s, %d bytes)", vid, lang, source, len(text))
        return lang, source, [], "empty_vtt"
    return lang, source, segments, None


def _validate(info: dict, settings: Settings):
    platform = PLATFORMS.get(info.get("extractor_key"))
    if platform is None:
        raise ExtractError("Solo se admiten vídeos de YouTube y TikTok.")
    if info.get("is_live"):
        raise ExtractError("No se pueden transcribir directos en curso.")
    duration = info.get("duration")
    if duration and duration > settings.max_duration_min * 60:
        raise ExtractError(f"El vídeo dura más de {settings.max_duration_min} min (límite del servidor).")
    return platform, duration


def extract(url: str, settings: Settings, ydl_factory=yt_dlp.YoutubeDL, transcriber=None, sleep=time.sleep) -> dict:
    routes = _routes(settings)
    found = None  # (info, platform, duration, lang, source, segments, whisper_reason)
    for i, (route, proxy) in enumerate(routes):
        last = i == len(routes) - 1
        try:
            with ydl_factory(_base_opts(settings, proxy)) as ydl:
                info = ydl.extract_info(url, download=False)
                platform, duration = _validate(info, settings)
                found = (info, platform, duration, *_fetch_subtitles(ydl, info, sleep, route))
        except yt_dlp.utils.DownloadError as e:
            if found is None and last:
                raise _friendly(e) from e
            log.warning("extract: route=%s failed (%s)%s", route, type(e).__name__,
                        "" if last else "; retrying with route=direct")
            continue
        reason = found[-1]
        if found[5] or not (reason or "").startswith("subtitle_download_failed") or last:
            break
        log.warning("subtitles: route=%s failed for %s (%s); retrying with route=direct", route, info.get("id"), reason)

    info, platform, duration, lang, source, segments, whisper_reason = found

    if not segments:
        log.warning("whisper fallback for %s: reason=%s", info.get("id"), whisper_reason)
        lang, segments = _transcribe_audio(url, settings, ydl_factory, transcriber)
        source = "whisper"

    if not segments:
        raise ExtractError("El vídeo no tiene voz que transcribir.")

    title = info.get("title") or (info.get("description") or "")[:80] or None
    result = {
        "platform": platform,
        "videoId": str(info.get("id")),
        "url": url,
        "title": title,
        "author": info.get("uploader") or info.get("channel"),
        "durationSeconds": duration,
        "language": lang,
        "source": source,
        "segments": segments,
    }
    if source == "whisper":
        result["whisperReason"] = whisper_reason
    return result


def _transcribe_audio(url, settings, ydl_factory, transcriber):
    transcriber = transcriber or whisper_transcriber(settings)
    with tempfile.TemporaryDirectory(prefix="vtt-") as tmp:
        routes = _routes(settings)
        for i, (route, proxy) in enumerate(routes):
            opts = _base_opts(settings, proxy) | {
                "format": "bestaudio/best",
                "outtmpl": os.path.join(tmp, "audio.%(ext)s"),
            }
            try:
                with ydl_factory(opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                break
            except yt_dlp.utils.DownloadError as e:
                if i == len(routes) - 1:
                    raise _friendly(e) from e
                log.warning("audio: route=%s failed (%s); retrying with route=direct", route, type(e).__name__)
        downloads = info.get("requested_downloads") or []
        path = downloads[0].get("filepath") if downloads else None
        if not path:
            found = glob.glob(os.path.join(tmp, "audio.*"))
            path = found[0] if found else None
        if not path:
            raise ExtractError("No se pudo descargar el audio del vídeo.")
        return transcriber(path)
