import logging
import os
import re
from dataclasses import dataclass

log = logging.getLogger("vtt.config")

# Solo proxies locales (p. ej. wireproxy/WARP en 127.0.0.1): las cookies de YouTube viajan por el
# proxy, asi que nunca deben salir hacia un proxy de terceros por un error de configuracion.
_LOCAL_PROXY = re.compile(r"^(socks5h?|socks4a?|https?)://(127\.0\.0\.1|localhost|\[::1\]):\d{1,5}/?$")


def _local_proxy(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    if _LOCAL_PROXY.match(value):
        return value
    log.warning("YTDLP_PROXY ignorado: solo se admiten proxies locales (127.0.0.1/localhost).")
    return None


@dataclass
class Settings:
    server_secret: str
    whisper_model: str = "small"
    whisper_compute: str = "int8"
    whisper_threads: int = 3
    max_duration_min: int = 90
    cookies_file: str | None = None
    ytdlp_proxy: str | None = None
    job_ttl_min: int = 60
    worker_url: str | None = None
    tunnel_metrics_url: str = "http://127.0.0.1:20241"

    @classmethod
    def from_env(cls) -> "Settings":
        secret = os.environ.get("SERVER_SECRET")
        if not secret:
            raise RuntimeError("Falta la variable de entorno SERVER_SECRET.")
        env = os.environ.get
        cookies = env("COOKIES_FILE")
        return cls(
            server_secret=secret,
            whisper_model=env("WHISPER_MODEL", "small"),
            whisper_compute=env("WHISPER_COMPUTE", "int8"),
            whisper_threads=int(env("WHISPER_THREADS", "3")),
            max_duration_min=int(env("MAX_DURATION_MIN", "90")),
            cookies_file=cookies if cookies and os.path.isfile(cookies) else None,
            ytdlp_proxy=_local_proxy(env("YTDLP_PROXY")),
            job_ttl_min=int(env("JOB_TTL_MIN", "60")),
            worker_url=env("WORKER_URL") or None,
            tunnel_metrics_url=env("TUNNEL_METRICS_URL", "http://127.0.0.1:20241"),
        )
