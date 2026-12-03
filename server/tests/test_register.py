import requests

from app.config import Settings
from app.register import read_tunnel_url, register_once


class Resp:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


class FakeHttp:
    def __init__(self, metrics=None, metrics_error=False, post_status=200):
        self.metrics = metrics
        self.metrics_error = metrics_error
        self.post_status = post_status
        self.posts = []

    def get(self, url, timeout):
        if self.metrics_error:
            raise requests.ConnectionError("down")
        assert url == "http://127.0.0.1:20241/quicktunnel"
        return Resp(200, self.metrics)

    def post(self, url, json, headers, timeout):
        self.posts.append((url, json, headers))
        return Resp(self.post_status)


def settings():
    return Settings(server_secret="s", worker_url="https://w.example.dev")


def test_read_tunnel_url():
    http = FakeHttp(metrics={"hostname": "abc.trycloudflare.com"})
    assert read_tunnel_url("http://127.0.0.1:20241", http=http) == "https://abc.trycloudflare.com"


def test_read_tunnel_url_empty_or_down():
    assert read_tunnel_url("http://127.0.0.1:20241", http=FakeHttp(metrics={"hostname": ""})) is None
    assert read_tunnel_url("http://127.0.0.1:20241", http=FakeHttp(metrics_error=True)) is None


def test_register_new_url_posts_to_worker():
    http = FakeHttp(metrics={"hostname": "abc.trycloudflare.com"})
    assert register_once(settings(), None, http=http) == "https://abc.trycloudflare.com"
    assert http.posts == [
        ("https://w.example.dev/register", {"url": "https://abc.trycloudflare.com"}, {"X-Server-Secret": "s"})
    ]


def test_register_same_url_no_post():
    http = FakeHttp(metrics={"hostname": "abc.trycloudflare.com"})
    assert register_once(settings(), "https://abc.trycloudflare.com", http=http) == "https://abc.trycloudflare.com"
    assert http.posts == []


def test_register_metrics_down_no_post():
    http = FakeHttp(metrics_error=True)
    assert register_once(settings(), "https://old.trycloudflare.com", http=http) == "https://old.trycloudflare.com"
    assert http.posts == []


def test_register_worker_error_keeps_last_url():
    http = FakeHttp(metrics={"hostname": "new.trycloudflare.com"}, post_status=500)
    assert register_once(settings(), "https://old.trycloudflare.com", http=http) == "https://old.trycloudflare.com"
    assert len(http.posts) == 1
