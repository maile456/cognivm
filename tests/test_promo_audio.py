from __future__ import annotations

import wave
from pathlib import Path

import cv2


ROOT = Path(__file__).resolve().parents[1]


def test_promo_audio_video_and_subtitle_artifacts() -> None:
    video = ROOT / "promo" / "promo.mp4"
    wav_path = ROOT / "promo" / "voiceover.wav"
    srt = ROOT / "promo" / "subtitles.srt"

    assert video.stat().st_size > 500_000
    assert wav_path.stat().st_size > 100_000
    cap = cv2.VideoCapture(str(video))
    try:
        assert cap.isOpened()
        assert int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) == 1920
        assert int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 1080
        assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 1152
        assert round(cap.get(cv2.CAP_PROP_FPS), 2) == 24.0
    finally:
        cap.release()

    with wave.open(str(wav_path), "rb") as source:
        assert source.getnchannels() == 1
        assert source.getframerate() == 22050
        assert round(source.getnframes() / source.getframerate(), 2) == 48.0

    subtitle_text = srt.read_text(encoding="utf-8")
    assert subtitle_text.count("-->") == 6
    assert "CogniVM is a local memory layer" in subtitle_text
    assert "CogniVM 是面向编程智能体的本地记忆层" in subtitle_text
