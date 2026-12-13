from __future__ import annotations

import re
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np

from promo.build_audio import SEGMENTS, ffmpeg_exe, write_subtitles
from promo.build_video import evidence

ROOT = Path(__file__).resolve().parents[1]


def test_promo_audio_video_and_subtitle_artifacts(tmp_path: Path) -> None:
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
        assert source.getsampwidth() == 2
        assert source.getframerate() == 22050
        rate = source.getframerate()
        assert source.getnframes() == 48 * rate
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")

    generated = tmp_path / "subtitles.srt"
    write_subtitles(generated)
    subtitle_text = srt.read_text(encoding="utf-8")
    assert subtitle_text == generated.read_text(encoding="utf-8")
    assert subtitle_text.count("-->") == len(SEGMENTS) == 11
    # Compare the delivered audio with the source, allowing AAC end padding.
    raw = subprocess.check_output([
        ffmpeg_exe(), "-v", "error", "-xerror", "-i", str(video),
        "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-ar", str(rate), "pipe:1",
    ])
    decoded = np.frombuffer(raw, dtype="<i2")
    assert 0 <= len(decoded) - len(pcm) < 1024
    previous_end = 0.0
    for start, end, en, zh in SEGMENTS:
        assert previous_end == start < end
        assert re.search("[A-Za-z]", en) and re.search("[\u4e00-\u9fff]", zh)
        window = slice(round(start * rate), round(end * rate))
        source_cue = pcm[window].astype(float)
        movie_cue = decoded[window].astype(float)
        for audio in (source_cue, movie_cue):
            assert np.count_nonzero(np.abs(audio) > 100) > rate // 4, en
            assert np.max(np.abs(audio[-rate // 10:])) < 40, en
        assert np.corrcoef(source_cue, movie_cue)[0, 1] > 0.95, en
        previous_end = end
    assert previous_end == 48.0


def test_promo_evidence_matches_narrated_comparison() -> None:
    trial, public = evidence()
    for method, exact in (("Register", 39), ("LastWrite", 35)):
        assert (trial[method]["exact"], trial[method]["n"]) == (exact, 48)
    for dataset in public.values():
        assert dataset["Register"] == dataset["LatestCue"] >= dataset["StemBM25"]
