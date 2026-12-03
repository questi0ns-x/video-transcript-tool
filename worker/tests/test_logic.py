import pytest

from logic import (
    SERVER_DOWN_MESSAGE,
    access_ok,
    classify_url,
    done_status,
    server_down_status,
    youtube_result,
)

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VID}",
        f"https://youtu.be/{VID}?si=abc",
        f"https://youtube.com/shorts/{VID}",
        f"https://m.youtube.com/live/{VID}",
        f"https://www.youtube.com/embed/{VID}",
    ],
)
def test_classify_youtube(url):
    assert classify_url(url) == ("youtube", VID)


@pytest.mark.parametrize(
    "url",
    [
        "https://vm.tiktok.com/ZMabc123/",
        "https://www.tiktok.com/@user/video/7300000000000000000",
        "https://m.tiktok.com/v/7300000000000000000.html",
    ],
)
def test_classify_tiktok(url):
    assert classify_url(url) == ("tiktok", None)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/playlist?list=PL123",
        "https://www.youtube.com/@canal",
        "https://www.tiktok.com/@user",
        "https://vimeo.com/123",
        "not a url",
        "",
        "ftp://youtu.be/" + VID,
    ],
)
def test_classify_rejects(url):
    assert classify_url(url) is None


def test_access_ok():
    assert access_ok("a", "a") is True
    assert access_ok("a", "b") is False
    assert access_ok("a", "") is False
    assert access_ok(None, "a") is False
    assert access_ok("a", None) is False


def test_youtube_result_auto():
    segs = [{"start": 0.0, "duration": 2.0, "text": "a"}, {"start": 10.0, "duration": 2.5, "text": "b"}]
    r = youtube_result(VID, "https://youtu.be/" + VID, {"title": "T", "author": "C"}, "en", True, segs)
    assert r == {
        "platform": "youtube",
        "videoId": VID,
        "url": "https://youtu.be/" + VID,
        "title": "T",
        "author": "C",
        "durationSeconds": 12.5,
        "language": "en",
        "source": "auto",
        "segments": segs,
    }


def test_youtube_result_manual_empty():
    r = youtube_result(VID, "u", {"title": None, "author": None}, "es", False, [])
    assert r["source"] == "manual" and r["durationSeconds"] is None


def test_statuses():
    assert done_status({"x": 1}) == {"jobId": None, "status": "done", "position": None, "result": {"x": 1}, "error": None}
    assert server_down_status() == {
        "jobId": None,
        "status": "error",
        "position": None,
        "result": None,
        "error": SERVER_DOWN_MESSAGE,
    }
    assert SERVER_DOWN_MESSAGE == "El servidor de transcripción está apagado o no responde."
