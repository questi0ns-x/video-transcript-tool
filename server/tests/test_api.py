import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.jobs import JobQueue
from app.main import create_app

H = {"X-Server-Secret": "s"}


@pytest.fixture
def queue():
    return JobQueue(processor=lambda url: {"url": url}, ttl_seconds=60)


@pytest.fixture
def client(queue):
    return TestClient(create_app(Settings(server_secret="s"), queue))


def test_api_requires_secret(client):
    assert client.post("/jobs", json={"url": "x"}).status_code == 401
    assert client.post("/jobs", json={"url": "x"}, headers={"X-Server-Secret": "bad"}).status_code == 401
    assert client.get("/jobs/abc").status_code == 401


def test_health_is_open(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_api_unknown_job_404(client):
    assert client.get("/jobs/nope", headers=H).status_code == 404


def test_api_roundtrip(client, queue):
    r = client.post("/jobs", json={"url": "https://youtu.be/x"}, headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "queued" and body["position"] == 1
    queue.process_next()
    done = client.get(f"/jobs/{body['jobId']}", headers=H).json()
    assert done["status"] == "done" and done["result"] == {"url": "https://youtu.be/x"}
