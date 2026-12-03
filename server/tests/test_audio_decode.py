import math
import struct
import wave

from faster_whisper.audio import decode_audio


def test_faster_whisper_can_decode_audio_with_installed_av(tmp_path):
    path = tmp_path / "tone.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 10))) for i in range(16000)))
    audio = decode_audio(str(path), sampling_rate=16000)
    assert 15000 < len(audio) <= 16000
