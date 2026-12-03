import glob
import os
import tempfile
import threading

import requests
import yt_dlp

from .config import Settings
from .subtitles import parse_vtt, pick_track

PLATFORMS = {"Youtube": "youtube", "TikTok": "tiktok"}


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


def _base_opts(settings: Settings) -> dict:
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True}
    if settings.cookies_file:
        opts["cookiefile"] = settings.cookies_file
    return opts


def extract(url: str, settings: Settings, ydl_factory=yt_dlp.YoutubeDL, transcriber=None) -> dict:
    try:
        with ydl_factory(_base_opts(settings)) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise _friendly(e) from e

    platform = PLATFORMS.get(info.get("extractor_key"))
    if platform is None:
        raise ExtractError("Solo se admiten vídeos de YouTube y TikTok.")
    if info.get("is_live"):
        raise ExtractError("No se pueden transcribir directos en curso.")
    duration = info.get("duration")
    if duration and duration > settings.max_duration_min * 60:
        raise ExtractError(
            f"El vídeo dura más de {settings.max_duration_min} min (límite del servidor)."
        )

    segments = []
    track = pick_track(info)
    if track:
        lang, source, sub_url = track
        try:
            resp = requests.get(sub_url, timeout=30)
            resp.raise_for_status()
            segments = parse_vtt(resp.text)
        except requests.RequestException:
            segments = []
    if not segments:
        lang, segments = _transcribe_audio(url, settings, ydl_factory, transcriber)
        source = "whisper"

    if not segments:
        raise ExtractError("El vídeo no tiene voz que transcribir.")

    title = info.get("title") or (info.get("description") or "")[:80] or None
    return {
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


def _transcribe_audio(url, settings, ydl_factory, transcriber):
    transcriber = transcriber or whisper_transcriber(settings)
    with tempfile.TemporaryDirectory(prefix="vtt-") as tmp:
        opts = _base_opts(settings) | {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(tmp, "audio.%(ext)s"),
        }
        try:
            with ydl_factory(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except yt_dlp.utils.DownloadError as e:
            raise _friendly(e) from e
        downloads = info.get("requested_downloads") or []
        path = downloads[0].get("filepath") if downloads else None
        if not path:
            found = glob.glob(os.path.join(tmp, "audio.*"))
            path = found[0] if found else None
        if not path:
            raise ExtractError("No se pudo descargar el audio del vídeo.")
        return transcriber(path)
