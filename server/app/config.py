import os
from dataclasses import dataclass


@dataclass
class Settings:
    server_secret: str
    whisper_model: str = "small"
    whisper_compute: str = "int8"
    whisper_threads: int = 3
    max_duration_min: int = 90
    cookies_file: str | None = None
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
            job_ttl_min=int(env("JOB_TTL_MIN", "60")),
            worker_url=env("WORKER_URL") or None,
            tunnel_metrics_url=env("TUNNEL_METRICS_URL", "http://127.0.0.1:20241"),
        )
