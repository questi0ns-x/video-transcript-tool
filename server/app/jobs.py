import logging
import threading
import time
import uuid
from collections import deque
from typing import Callable

from .extract import ExtractError

log = logging.getLogger("vtt.jobs")


class JobQueue:
    """Cola en memoria: un trabajo a la vez, resultados olvidados tras ttl."""

    def __init__(self, processor: Callable[[str], dict], ttl_seconds: int, clock=time.monotonic):
        self._processor = processor
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._pending: deque[str] = deque()
        self._jobs: dict[str, dict] = {}

    def submit(self, url: str) -> str:
        job_id = uuid.uuid4().hex
        with self._lock:
            self._jobs[job_id] = {"url": url, "status": "queued", "result": None, "error": None, "finished": None}
            self._pending.append(job_id)
        self._wake.set()
        return job_id

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            self._expire()
            job = self._jobs.get(job_id)
            if job is None:
                return None
            position = None
            if job["status"] == "queued":
                position = list(self._pending).index(job_id) + 1
            return {
                "jobId": job_id,
                "status": job["status"],
                "position": position,
                "result": job["result"],
                "error": job["error"],
            }

    def process_next(self) -> bool:
        with self._lock:
            if not self._pending:
                return False
            job_id = self._pending.popleft()
            job = self._jobs[job_id]
            job["status"] = "running"
            url = job["url"]
        try:
            result, error, status = self._processor(url), None, "done"
        except ExtractError as e:
            result, error, status = None, str(e), "error"
        except Exception:
            log.exception("job %s failed", job_id)
            result, error, status = None, "Error inesperado en el servidor.", "error"
        with self._lock:
            job.update(status=status, result=result, error=error, finished=self._clock())
        return True

    def start(self) -> None:
        def loop():
            while True:
                if not self.process_next():
                    self._wake.wait(timeout=5)
                    self._wake.clear()

        threading.Thread(target=loop, name="vtt-worker", daemon=True).start()

    def _expire(self) -> None:
        now = self._clock()
        for job_id in [
            j for j, job in self._jobs.items() if job["finished"] is not None and now - job["finished"] > self._ttl
        ]:
            del self._jobs[job_id]
