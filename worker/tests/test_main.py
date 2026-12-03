import sys
import types

import pytest
import requests
from fastapi.testclient import TestClient

sys.modules.setdefault("workers", types.SimpleNamespace(asgi=types.SimpleNamespace(entrypoint=lambda app: None)))

import main  # noqa: E402

H = {"X-Access-Code": "code"}


class Resp:
    def __init__(self, status, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "code")
    monkeypatch.setenv("SERVER_SECRET", "s")
    monkeypatch.setenv("SERVER_URL", "http://server.test")
    return TestClient(main.app)


def test_get_job_server_unreachable_is_503(client, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(main.requests, "get", boom)
    r = client.get("/jobs/abc", headers=H)
    assert r.status_code == 503
    assert r.json()["detail"] == "El servidor de transcripción está apagado o no responde."


def test_get_job_server_500_is_503(client, monkeypatch):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(502))
    assert client.get("/jobs/abc", headers=H).status_code == 503


def test_get_job_lost_is_404(client, monkeypatch):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(404))
    r = client.get("/jobs/abc", headers=H)
    assert r.status_code == 404
    assert r.json()["detail"] == "El trabajo se perdió (el servidor se reinició)."


def test_get_job_passes_status_through(client, monkeypatch):
    status = {"jobId": "abc", "status": "running", "position": None, "result": None, "error": None}
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, status))
    assert client.get("/jobs/abc", headers=H).json() == status


def test_create_job_tiktok_server_down_is_error_status(client, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(main.requests, "post", boom)
    r = client.post("/jobs", json={"url": "https://vm.tiktok.com/abc/"}, headers=H)
    assert r.status_code == 200
    assert r.json()["status"] == "error"


def test_requires_access_code(client):
    assert client.get("/jobs/abc").status_code == 401
