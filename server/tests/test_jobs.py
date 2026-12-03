from app.extract import ExtractError
from app.jobs import JobQueue


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_positions_and_sequential():
    q = JobQueue(processor=lambda url: {"url": url}, ttl_seconds=60)
    a, b = q.submit("u1"), q.submit("u2")
    assert q.get(a)["position"] == 1 and q.get(a)["status"] == "queued"
    assert q.get(b)["position"] == 2
    assert q.process_next() is True
    assert q.get(a) == {"jobId": a, "status": "done", "position": None, "result": {"url": "u1"}, "error": None}
    assert q.get(b)["position"] == 1


def test_process_next_false_when_empty():
    assert JobQueue(processor=lambda u: {}, ttl_seconds=60).process_next() is False


def test_running_status_seen_by_get():
    seen = {}

    def proc(url):
        seen["status"] = q.get(job)["status"]
        return {}

    q = JobQueue(processor=proc, ttl_seconds=60)
    job = q.submit("u")
    q.process_next()
    assert seen["status"] == "running"


def test_extract_error_becomes_job_error():
    def boom(url):
        raise ExtractError("sin audio")

    q = JobQueue(processor=boom, ttl_seconds=60)
    j = q.submit("u")
    q.process_next()
    assert q.get(j) == {"jobId": j, "status": "error", "position": None, "result": None, "error": "sin audio"}


def test_unexpected_exception_does_not_kill_queue():
    calls = []

    def proc(url):
        calls.append(url)
        if url == "bad":
            raise RuntimeError("kaboom")
        return {"ok": True}

    q = JobQueue(processor=proc, ttl_seconds=60)
    bad, good = q.submit("bad"), q.submit("good")
    q.process_next()
    q.process_next()
    assert q.get(bad)["error"] == "Error inesperado en el servidor."
    assert q.get(good)["status"] == "done"


def test_expired_jobs_are_forgotten():
    clock = Clock()
    q = JobQueue(processor=lambda u: {}, ttl_seconds=60, clock=clock)
    j = q.submit("u")
    q.process_next()
    clock.t = 59
    assert q.get(j) is not None
    clock.t = 61
    assert q.get(j) is None


def test_unknown_job_is_none():
    assert JobQueue(processor=lambda u: {}, ttl_seconds=60).get("nope") is None
