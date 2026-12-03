"""Registra en el Worker la URL publica del tunel rapido de cloudflared.

cloudflared expone la URL en su servidor de metricas (/quicktunnel). Se
ejecuta como servicio aparte: `python -m app.register`.
"""

import logging
import time

import requests

from .config import Settings

log = logging.getLogger("vtt.register")
POLL_SECONDS = 30
FORCE_EVERY = 20  # reenvia la URL cada ~10 min por si el Worker perdio el KV


def read_tunnel_url(metrics_url: str, http=requests) -> str | None:
    try:
        resp = http.get(f"{metrics_url.rstrip('/')}/quicktunnel", timeout=5)
        hostname = (resp.json() or {}).get("hostname")
    except (requests.RequestException, ValueError):
        return None
    return f"https://{hostname}" if hostname else None


def register_once(settings: Settings, last_url: str | None, http=requests) -> str | None:
    url = read_tunnel_url(settings.tunnel_metrics_url, http=http)
    if url is None or url == last_url:
        return last_url
    try:
        resp = http.post(
            f"{settings.worker_url.rstrip('/')}/register",
            json={"url": url},
            headers={"X-Server-Secret": settings.server_secret},
            timeout=10,
        )
    except requests.RequestException as e:
        log.warning("no se pudo registrar %s: %s", url, e)
        return last_url
    if resp.status_code != 200:
        log.warning("el Worker rechazo el registro (%s)", resp.status_code)
        return last_url
    log.info("registrado %s", url)
    return url


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    if not settings.worker_url:
        raise RuntimeError("Falta la variable de entorno WORKER_URL.")
    last_url, loops = None, 0
    while True:
        if loops % FORCE_EVERY == 0:
            last_url = None
        last_url = register_once(settings, last_url)
        loops += 1
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
