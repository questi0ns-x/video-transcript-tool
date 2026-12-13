import io
import logging
import os

import pytest
import yt_dlp
from yt_dlp.networking.common import Response
from yt_dlp.networking.exceptions import HTTPError, TransportError

from app.config import Settings
from app.extract import ExtractError, extract

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nhola\n"


def settings(**kw):
    return Settings(server_secret="s", **kw)


class FakeYDL:
    """Factory compatible con yt_dlp.YoutubeDL(opts) usado como context manager."""

    def __init__(self, info=None, error=None, vtt=None):
        self.info = info
        self.error = error
        self.downloaded = False
        self.opts = []
        # Respuestas de urlopen en orden: str = cuerpo, int = HTTPError, Exception = se lanza.
        self.vtt = list(vtt or [])
        self.urlopen_calls = []  # (opts de la sesion, url)

    def __call__(self, opts):
        self.opts.append(opts)
        return _Session(self, opts)


class _Session:
    def __init__(self, fake, opts):
        self.fake, self.opts = fake, opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        if self.fake.error:
            raise self.fake.error
        info = dict(self.fake.info)
        if download:
            self.fake.downloaded = True
            path = self.opts["outtmpl"].replace("%(ext)s", "m4a")
            with open(path, "wb") as f:
                f.write(b"audio")
            info["requested_downloads"] = [{"filepath": path}]
        return info

    def urlopen(self, url):
        self.fake.urlopen_calls.append((self.opts, url))
        item = self.fake.vtt.pop(0)
        if isinstance(item, int):
            raise HTTPError(Response(io.BytesIO(b""), url, {}, status=item))
        if isinstance(item, Exception):
            raise item
        return io.BytesIO(item.encode("utf-8"))


def fake_transcriber(path):
    assert os.path.exists(path)
    return "es", [{"start": 0.0, "duration": 3.0, "text": "hola"}]


def yt_info(**kw):
    base = {
        "id": "aaaaaaaaaaa",
        "extractor_key": "Youtube",
        "title": "Título",
        "uploader": "Canal",
        "duration": 120,
        "subtitles": {},
        "automatic_captions": {},
    }
    base.update(kw)
    return base


SUB_URL = "https://www.youtube.com/api/timedtext?v=aaaaaaaaaaa&signature=SECRETSIG"
WITH_SUBS = {"subtitles": {"es": [{"ext": "vtt", "url": SUB_URL}]}}


class Sleeps(list):
    def __call__(self, seconds):
        self.append(seconds)


def run(ydl, **kw):
    return extract("https://youtu.be/aaaaaaaaaaa", settings(**kw), ydl_factory=ydl,
                   transcriber=fake_transcriber, sleep=Sleeps())


def test_too_long_rejected_before_download():
    ydl = FakeYDL(info=yt_info(duration=91 * 60))
    with pytest.raises(ExtractError, match="dura más de 90 min"):
        extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=ydl, transcriber=fake_transcriber)
    assert ydl.downloaded is False


def test_uses_subtitles_when_present():
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=[VTT])
    result = run(ydl)
    assert ydl.downloaded is False
    assert result == {
        "platform": "youtube",
        "videoId": "aaaaaaaaaaa",
        "url": "https://youtu.be/aaaaaaaaaaa",
        "title": "Título",
        "author": "Canal",
        "durationSeconds": 120,
        "language": "es",
        "source": "manual",
        "segments": [{"start": 1.0, "duration": 2.0, "text": "hola"}],
    }


def test_subtitles_downloaded_with_the_ytdlp_session(tmp_path):
    cookies = tmp_path / "c.txt"
    cookies.write_text("#")
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=[VTT])
    run(ydl, cookies_file=str(cookies))
    (session_opts, url), = ydl.urlopen_calls
    assert url == SUB_URL
    assert session_opts["cookiefile"] == str(cookies)


def test_subtitle_429_then_200_uses_subtitles():
    sleeps = Sleeps()
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=[429, VTT])
    result = extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=ydl,
                     transcriber=fake_transcriber, sleep=sleeps)
    assert result["source"] == "manual"
    assert "whisperReason" not in result
    assert ydl.downloaded is False
    assert sleeps == [5]


def test_subtitle_download_always_failing_falls_back_to_whisper(caplog):
    sleeps = Sleeps()
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=[429, 503, 429])
    with caplog.at_level(logging.INFO, logger="vtt.extract"):
        result = extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=ydl,
                         transcriber=fake_transcriber, sleep=sleeps)
    assert result["source"] == "whisper"
    assert result["whisperReason"] == "subtitle_download_failed:429"
    assert ydl.downloaded is True
    assert sleeps == [5, 15]
    assert "status=429" in caplog.text and "host=www.youtube.com" in caplog.text
    assert "whisper fallback" in caplog.text
    assert "SECRETSIG" not in caplog.text and "timedtext" not in caplog.text


def test_subtitle_404_is_not_retried():
    sleeps = Sleeps()
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=[404])
    result = extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=ydl,
                     transcriber=fake_transcriber, sleep=sleeps)
    assert result["whisperReason"] == "subtitle_download_failed:404"
    assert sleeps == []


def test_subtitle_network_error_retried_then_whisper():
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=[TransportError("timed out")] * 3)
    result = run(ydl)
    assert result["whisperReason"] == "subtitle_download_failed:TransportError"


def test_no_track_uses_whisper_and_logs_keys(caplog):
    info = yt_info(subtitles={"live_chat": [{"ext": "json", "url": "x"}]},
                   automatic_captions={"fr": [{"ext": "vtt", "url": "x"}]})
    ydl = FakeYDL(info=info)
    with caplog.at_level(logging.INFO, logger="vtt.extract"):
        result = run(ydl)
    assert result["source"] == "whisper"
    assert result["whisperReason"] == "no_subtitles"
    assert ydl.urlopen_calls == []
    assert "subtitles=['live_chat']" in caplog.text
    assert "automatic_captions=['fr']" in caplog.text


def test_empty_vtt_falls_back_to_whisper(caplog):
    ydl = FakeYDL(info=yt_info(**WITH_SUBS), vtt=["WEBVTT\n\n"])
    with caplog.at_level(logging.INFO, logger="vtt.extract"):
        result = run(ydl)
    assert result["source"] == "whisper"
    assert result["whisperReason"] == "empty_vtt"
    assert "empty vtt" in caplog.text


def test_falls_back_to_whisper_and_cleans_audio():
    ydl = FakeYDL(info=yt_info())
    result = run(ydl)
    assert ydl.downloaded is True
    assert result["source"] == "whisper"
    assert result["language"] == "es"
    assert result["segments"] == [{"start": 0.0, "duration": 3.0, "text": "hola"}]
    audio_dir = os.path.dirname(ydl.opts[-1]["outtmpl"])
    assert not os.path.exists(audio_dir)


def test_result_shape_tiktok_without_title():
    info = yt_info(id="7300", extractor_key="TikTok", title="", description="x" * 200, uploader="user")
    ydl = FakeYDL(info=info)
    result = extract("https://www.tiktok.com/@user/video/7300", settings(), ydl_factory=ydl, transcriber=fake_transcriber)
    assert result["platform"] == "tiktok"
    assert result["title"] == "x" * 80
    assert result["author"] == "user"


def test_other_sites_rejected():
    ydl = FakeYDL(info=yt_info(extractor_key="Vimeo"))
    with pytest.raises(ExtractError, match="Solo se admiten"):
        extract("https://vimeo.com/1", settings(), ydl_factory=ydl, transcriber=fake_transcriber)


def test_bot_block_message():
    err = yt_dlp.utils.DownloadError("ERROR: Sign in to confirm you're not a bot")
    with pytest.raises(ExtractError, match="YouTube bloqueó al servidor"):
        extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=FakeYDL(error=err), transcriber=fake_transcriber)


def test_generic_download_error_message():
    err = yt_dlp.utils.DownloadError("ERROR: Video unavailable")
    with pytest.raises(ExtractError, match="No se pudo obtener el vídeo"):
        extract("https://youtu.be/aaaaaaaaaaa", settings(), ydl_factory=FakeYDL(error=err), transcriber=fake_transcriber)


def test_settings_from_env(monkeypatch, tmp_path):
    cookies = tmp_path / "c.txt"
    cookies.write_text("#")
    monkeypatch.setenv("SERVER_SECRET", "abc")
    monkeypatch.setenv("MAX_DURATION_MIN", "30")
    monkeypatch.setenv("COOKIES_FILE", str(cookies))
    s = Settings.from_env()
    assert (s.server_secret, s.max_duration_min, s.whisper_model, s.whisper_threads) == ("abc", 30, "small", 3)
    assert s.cookies_file == str(cookies)
    monkeypatch.setenv("COOKIES_FILE", str(tmp_path / "missing.txt"))
    assert Settings.from_env().cookies_file is None


def test_settings_requires_secret(monkeypatch):
    monkeypatch.delenv("SERVER_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        Settings.from_env()
