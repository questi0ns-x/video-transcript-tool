import hmac
import logging

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from .config import Settings
from .extract import extract
from .jobs import JobQueue


class JobRequest(BaseModel):
    url: str


def create_app(settings: Settings, queue: JobQueue) -> FastAPI:
    app = FastAPI(title="video-transcript-server")

    def check_secret(x_server_secret: str | None = Header(default=None)):
        if not x_server_secret or not hmac.compare_digest(x_server_secret, settings.server_secret):
            raise HTTPException(status_code=401, detail="Secreto incorrecto.")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/jobs", dependencies=[Depends(check_secret)])
    def create_job(req: JobRequest):
        return queue.get(queue.submit(req.url.strip()))

    @app.get("/jobs/{job_id}", dependencies=[Depends(check_secret)])
    def get_job(job_id: str):
        job = queue.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado.")
        return job

    return app


def build() -> FastAPI:
    """Fabrica para uvicorn: `uvicorn app.main:build --factory`."""
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    queue = JobQueue(processor=lambda url: extract(url, settings), ttl_seconds=settings.job_ttl_min * 60)
    queue.start()
    return create_app(settings, queue)
