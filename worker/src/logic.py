"""Logica pura del Worker (sin imports de `workers`), testeable con pytest."""

import hmac
import re
from urllib.parse import parse_qs, urlparse

SERVER_DOWN_MESSAGE = "El servidor de transcripción está apagado o no responde."
JOB_LOST_MESSAGE = "El trabajo se perdió (el servidor se reinició)."

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
TIKTOK_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}
TIKTOK_SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}
VIDEO_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{11}$")


def _youtube_id(parsed) -> str | None:
    host = parsed.hostname
    parts = [p for p in parsed.path.split("/") if p]
    if host == "youtu.be":
        candidate = parts[0] if parts else None
    elif parsed.path == "/watch":
        candidate = (parse_qs(parsed.query).get("v") or [None])[0]
    elif len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
        candidate = parts[1]
    else:
        candidate = None
    return candidate if candidate and VIDEO_ID_RE.match(candidate) else None


def classify_url(url: str):
    """("youtube", video_id), ("tiktok", None) o None si no es un video soportado."""
    if not url or len(url) > 2048:
        return None
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if host in YOUTUBE_HOSTS:
        video_id = _youtube_id(parsed)
        return ("youtube", video_id) if video_id else None
    if host in TIKTOK_SHORT_HOSTS:
        return ("tiktok", None) if parsed.path.strip("/") else None
    if host in TIKTOK_HOSTS:
        return ("tiktok", None) if re.search(r"/(video|v)/\d+", parsed.path) else None
    return None


def access_ok(provided: str | None, expected: str | None) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


def youtube_result(video_id, url, meta, chosen_lang, is_generated, segments) -> dict:
    last = segments[-1] if segments else None
    return {
        "platform": "youtube",
        "videoId": video_id,
        "url": url,
        "title": meta.get("title"),
        "author": meta.get("author"),
        "durationSeconds": round(last["start"] + last["duration"], 3) if last else None,
        "language": chosen_lang,
        "source": "auto" if is_generated else "manual",
        "segments": segments,
    }


def _status(status, result=None, error=None, job_id=None, position=None) -> dict:
    return {"jobId": job_id, "status": status, "position": position, "result": result, "error": error}


def done_status(result: dict) -> dict:
    return _status("done", result=result)


def server_down_status() -> dict:
    return _status("error", error=SERVER_DOWN_MESSAGE)


# ---------- Markdown y nombre de archivo (mismo formato que la web) ----------

PLATFORM_LABELS = {"youtube": "YouTube", "tiktok": "TikTok"}
SOURCE_LABELS = {
    "manual": "subtítulos del creador",
    "auto": "subtítulos automáticos",
    "whisper": "voz a texto (Whisper)",
}
MAX_TITLE = 120
JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def format_timestamp(seconds) -> str:
    s = int(seconds)
    h, m = s // 3600, (s % 3600) // 60
    return f"{h:02d}:{m:02d}:{s % 60:02d}" if h > 0 else f"{m:02d}:{s % 60:02d}"


def group_segments(segments, max_seconds=20) -> list:
    blocks = []
    for seg in segments:
        if not blocks or seg["start"] - blocks[-1]["start"] >= max_seconds:
            blocks.append({"start": seg["start"], "texts": []})
        blocks[-1]["texts"].append(seg["text"])
    return [{"start": b["start"], "text": re.sub(r"\s+", " ", " ".join(b["texts"])).strip()} for b in blocks]


def to_markdown(result: dict) -> str:
    duration = result.get("durationSeconds")
    header = [
        ("Plataforma", PLATFORM_LABELS.get(result.get("platform"))),
        ("Autor", result.get("author")),
        ("URL", result.get("url")),
        ("Duración", format_timestamp(duration) if duration is not None else None),
        ("Idioma", result.get("language")),
        ("Fuente", SOURCE_LABELS.get(result.get("source"))),
    ]
    head = "\n".join(f"- {label}: {value}" for label, value in header if value not in (None, ""))
    body = "\n".join(f"[{format_timestamp(b['start'])}] {b['text']}" for b in group_segments(result.get("segments") or []))
    return f"# {result.get('title') or result.get('videoId')}\n\n{head}\n\n## Transcripción\n\n{body}\n"


def _sanitize(title) -> str:
    text = re.sub(r'[\\/:*?"<>|]', "", title or "")
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()[:MAX_TITLE]
    return re.sub(r"[\s.]+$", "", text)


def build_filename(result: dict) -> str:
    base = _sanitize(result.get("title")) or _sanitize(result.get("videoId")) or "video"
    return f"{base} - {PLATFORM_LABELS.get(result.get('platform'), 'Video')}.md"


def with_markdown(status: dict) -> dict:
    """Añade `markdown` y `filename` al estado cuando el trabajo ha terminado."""
    result = status.get("result") if status.get("status") == "done" else None
    return {
        **status,
        "filename": build_filename(result) if result else None,
        "markdown": to_markdown(result) if result else None,
    }
