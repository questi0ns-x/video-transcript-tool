import re

PREFERRED_LANGS = ("es", "en")
_TIME_RE = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})\.(\d{3})")
_TAG_RE = re.compile(r"<[^>]*>")


def _vtt_url(formats):
    for fmt in formats or []:
        if fmt.get("ext") == "vtt" and fmt.get("url"):
            return fmt["url"]
    return None


def pick_track(info: dict):
    """Devuelve (idioma, "manual"|"auto", url) o None.

    En los automaticos, YouTube lista traducciones a todos los idiomas;
    solo las claves "-orig" son el audio real del video.
    """
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}

    for lang in PREFERRED_LANGS:
        url = _vtt_url(manual.get(lang))
        if url:
            return lang, "manual", url
    for lang in PREFERRED_LANGS:
        url = _vtt_url(auto.get(f"{lang}-orig"))
        if url:
            return lang, "auto", url
    for lang, formats in manual.items():
        if lang == "live_chat":
            continue
        url = _vtt_url(formats)
        if url:
            return lang, "manual", url
    for key, formats in auto.items():
        if key.endswith("-orig"):
            url = _vtt_url(formats)
            if url:
                return key[: -len("-orig")], "auto", url
    return None


def _seconds(match) -> float:
    h, m, s, ms = match.groups()
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_vtt(text: str) -> list[dict]:
    segments = []
    last_line = None
    for block in re.split(r"\r?\n\s*\r?\n", text):
        lines = block.splitlines()
        for i, line in enumerate(lines):
            if "-->" not in line:
                continue
            start_raw, end_raw = line.split("-->", 1)
            start_m = _TIME_RE.search(start_raw)
            end_m = _TIME_RE.search(end_raw)
            if not start_m or not end_m:
                break
            start, end = _seconds(start_m), _seconds(end_m)
            new_lines = []
            for raw in lines[i + 1 :]:
                clean = " ".join(_TAG_RE.sub("", raw).split())
                if clean and clean != last_line:
                    new_lines.append(clean)
                    last_line = clean
            if new_lines:
                segments.append(
                    {
                        "start": start,
                        "duration": round(end - start, 3),
                        "text": " ".join(new_lines),
                    }
                )
            break
    return segments
