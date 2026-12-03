from app.subtitles import parse_vtt, pick_track


def test_pick_prefers_manual_es():
    info = {
        "subtitles": {
            "en": [{"ext": "vtt", "url": "u-en"}],
            "es": [{"ext": "vtt", "url": "u-es"}],
        },
        "automatic_captions": {},
    }
    assert pick_track(info) == ("es", "manual", "u-es")


def test_pick_auto_uses_original_not_translation():
    info = {
        "subtitles": {},
        "automatic_captions": {
            "es": [{"ext": "vtt", "url": "translated"}],
            "en-orig": [{"ext": "vtt", "url": "orig"}],
        },
    }
    assert pick_track(info) == ("en", "auto", "orig")


def test_pick_any_manual_before_auto():
    info = {
        "subtitles": {"de": [{"ext": "srt", "url": "x"}, {"ext": "vtt", "url": "u-de"}]},
        "automatic_captions": {"fr-orig": [{"ext": "vtt", "url": "auto-fr"}]},
    }
    assert pick_track(info) == ("de", "manual", "u-de")


def test_pick_any_orig_auto():
    info = {"subtitles": None, "automatic_captions": {"fr": [{"ext": "vtt", "url": "t"}], "fr-orig": [{"ext": "vtt", "url": "o"}]}}
    assert pick_track(info) == ("fr", "auto", "o")


def test_pick_none_when_empty():
    assert pick_track({"subtitles": {}, "automatic_captions": {}}) is None
    assert pick_track({}) is None


def test_parse_vtt_dedupes_rolling_lines():
    vtt = (
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:02.000\nhola mundo\n\n"
        "00:00:02.000 --> 00:00:04.000\nhola mundo\nqué tal\n"
    )
    segs = parse_vtt(vtt)
    assert [s["text"] for s in segs] == ["hola mundo", "qué tal"]
    assert segs[1]["start"] == 2.0


def test_parse_vtt_strips_tags():
    vtt = "WEBVTT\n\n00:01:00.500 --> 00:01:02.000\n<c>uno</c><00:01:01.000><c> dos</c>\n"
    assert parse_vtt(vtt) == [{"start": 60.5, "duration": 1.5, "text": "uno dos"}]


def test_parse_vtt_handles_header_metadata_and_cue_settings():
    vtt = (
        "WEBVTT\nKind: captions\nLanguage: en\n\n"
        "1\n00:00:01.000 --> 00:00:03.000 align:start position:0%\nhello\n"
    )
    assert parse_vtt(vtt) == [{"start": 1.0, "duration": 2.0, "text": "hello"}]
