from logic import build_filename, format_timestamp, group_segments, to_markdown, with_markdown

YT = {
    "platform": "youtube",
    "videoId": "x",
    "url": "https://youtu.be/x",
    "title": "Hola",
    "author": "Canal",
    "durationSeconds": 754,
    "language": "es",
    "source": "whisper",
    "segments": [{"start": 65, "duration": 2, "text": "uno"}],
}


def test_format_timestamp():
    assert format_timestamp(0) == "00:00"
    assert format_timestamp(65.9) == "01:05"
    assert format_timestamp(3725) == "01:02:05"


def test_group_segments_20s_blocks_and_whitespace():
    segs = [{"start": s, "duration": 2, "text": f"t{s}"} for s in (0, 5, 12, 19.9, 20, 31)]
    assert group_segments(segs) == [{"start": 0, "text": "t0 t5 t12 t19.9"}, {"start": 20, "text": "t20 t31"}]
    segs = [{"start": 0, "duration": 2, "text": "en la  orilla "}, {"start": 2, "duration": 2, "text": " del  río"}]
    assert group_segments(segs) == [{"start": 0, "text": "en la orilla del río"}]
    assert group_segments([]) == []


def test_markdown_same_as_web():
    assert to_markdown(YT) == (
        "# Hola\n\n- Plataforma: YouTube\n- Autor: Canal\n- URL: https://youtu.be/x\n- Duración: 12:34\n"
        "- Idioma: es\n- Fuente: voz a texto (Whisper)\n\n## Transcripción\n\n[01:05] uno\n"
    )


def test_markdown_omits_null_fields():
    tt = {"platform": "tiktok", "videoId": "7300", "url": "https://vm.tiktok.com/a", "title": None, "author": None,
          "durationSeconds": None, "language": None, "source": "auto", "segments": [{"start": 0, "duration": 1, "text": "a"}]}
    assert to_markdown(tt) == (
        "# 7300\n\n- Plataforma: TikTok\n- URL: https://vm.tiktok.com/a\n- Fuente: subtítulos automáticos\n\n"
        "## Transcripción\n\n[00:00] a\n"
    )


def test_filename():
    assert build_filename(YT) == "Hola - YouTube.md"
    assert build_filename({**YT, "title": 'a/b:c*?"<>|\nd'}) == "abc d - YouTube.md"
    assert build_filename({**YT, "title": "x" * 130 + " ..."}) == "x" * 120 + " - YouTube.md"
    assert build_filename({**YT, "title": "", "platform": "tiktok", "videoId": "7300"}) == "7300 - TikTok.md"
    assert build_filename({**YT, "title": None, "videoId": None}) == "video - YouTube.md"


def test_with_markdown_only_when_done():
    done = {"jobId": None, "status": "done", "position": None, "result": YT, "error": None}
    out = with_markdown(done)
    assert out["filename"] == "Hola - YouTube.md" and out["markdown"].startswith("# Hola")
    queued = {"jobId": "a" * 32, "status": "queued", "position": 1, "result": None, "error": None}
    assert with_markdown(queued) == {**queued, "filename": None, "markdown": None}
