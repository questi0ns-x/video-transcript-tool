import sys
import types

import pytest
import requests
from fastapi.testclient import TestClient

sys.modules.setdefault("workers", types.SimpleNamespace(asgi=types.SimpleNamespace(entrypoint=lambda app: None)))

import main  # noqa: E402

H = {"X-Access-Code": "code"}
JID = "a" * 32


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
    r = client.get(f"/jobs/{JID}", headers=H)
    assert r.status_code == 503
    assert r.json()["detail"] == "El servidor de transcripción está apagado o no responde."


def test_get_job_server_500_is_503(client, monkeypatch):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(502))
    assert client.get(f"/jobs/{JID}", headers=H).status_code == 503


def test_get_job_lost_is_404(client, monkeypatch):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(404))
    r = client.get(f"/jobs/{JID}", headers=H)
    assert r.status_code == 404
    assert r.json()["detail"] == "El trabajo se perdió (el servidor se reinició)."


def test_get_job_passes_status_through(client, monkeypatch):
    status = {"jobId": JID, "status": "running", "position": None, "result": None, "error": None}
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, status))
    assert client.get(f"/jobs/{JID}", headers=H).json() == {**status, "filename": None, "markdown": None}


def test_create_job_tiktok_server_down_is_error_status(client, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(main.requests, "post", boom)
    r = client.post("/jobs", json={"url": "https://vm.tiktok.com/abc/"}, headers=H)
    assert r.status_code == 200
    assert r.json()["status"] == "error"


def test_requires_access_code(client):
    assert client.get(f"/jobs/{JID}").status_code == 401


def test_no_sync_handlers_or_dependencies():
    """Pyodide (Cloudflare) no puede crear hilos y FastAPI ejecuta en un hilo
    los endpoints y dependencias que no son async: deben ser todos async."""
    import inspect

    from fastapi.routing import APIRoute

    sync = []
    for route in main.app.routes:
        if not isinstance(route, APIRoute):
            continue
        calls = [route.endpoint] + [d.call for d in route.dependant.dependencies]
        sync += [f"{route.path}:{c.__name__}" for c in calls if not inspect.iscoroutinefunction(c)]
    assert sync == []


DONE = {"jobId": "a" * 32, "status": "done", "position": None, "error": None,
        "result": {"platform": "tiktok", "videoId": "7", "url": "u", "title": "T", "author": None,
                   "durationSeconds": None, "language": "es", "source": "whisper",
                   "segments": [{"start": 0, "duration": 1, "text": "hola"}]}}
JID = "a" * 32


def test_api_key_bearer_is_accepted(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "key123")
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, DONE))
    assert client.get(f"/jobs/{JID}", headers={"Authorization": "Bearer key123"}).status_code == 200
    assert client.get(f"/jobs/{JID}", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_api_key_unset_rejects_bearer(client, monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    assert client.get(f"/jobs/{JID}", headers={"Authorization": "Bearer "}).status_code == 401


def test_done_job_includes_markdown_and_filename(client, monkeypatch):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, DONE))
    body = client.get(f"/jobs/{JID}", headers=H).json()
    assert body["filename"] == "T - TikTok.md"
    assert "[00:00] hola" in body["markdown"]


def test_whisper_reason_passes_through(client, monkeypatch):
    done = {**DONE, "result": {**DONE["result"], "whisperReason": "subtitle_download_failed:429"}}
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, done))
    body = client.get(f"/jobs/{JID}", headers=H).json()
    assert body["result"]["whisperReason"] == "subtitle_download_failed:429"


def test_format_md_returns_markdown_text(client, monkeypatch):
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, DONE))
    r = client.get(f"/jobs/{JID}?format=md", headers=H)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert "T%20-%20TikTok.md" in r.headers["content-disposition"]
    assert r.text.startswith("# T")


def test_format_md_not_done_is_202_json(client, monkeypatch):
    queued = {**DONE, "status": "queued", "position": 2, "result": None}
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: Resp(200, queued))
    r = client.get(f"/jobs/{JID}?format=md", headers=H)
    assert r.status_code == 202
    assert r.json()["status"] == "queued"


def test_invalid_job_id_is_400(client):
    assert client.get("/jobs/..%2Fhealth", headers=H).status_code in (400, 404)
    assert client.get("/jobs/abc", headers=H).status_code == 400


def test_cors_allows_any_origin(client):
    r = client.options("/jobs", headers={"Origin": "https://mi-herramienta.example", "Access-Control-Request-Method": "POST",
                                          "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.headers.get("access-control-allow-origin") in ("*", "https://mi-herramienta.example")
