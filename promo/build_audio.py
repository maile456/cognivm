"""Generate offline narration, timed subtitles, and an audio-bearing promo MP4.

The narration uses Windows SAPI voices and the bundled imageio-ffmpeg binary.
No network or cloud service is required. The video is rendered first by
``build_video.py`` and then re-encoded with burned-in subtitles and AAC audio.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMO = ROOT / "promo"
VIDEO = PROMO / "promo.mp4"
WAV = PROMO / "voiceover.wav"
SRT = PROMO / "subtitles.srt"
PART = PROMO / "promo.with-audio.part.mp4"
TEXT = ROOT / ".tmp" / "promo-voiceover.txt"

# Timings match the six generated scenes in build_video.py.
SEGMENTS = [
    (0.0, 5.0, "CogniVM is a local memory layer for coding agents.", "CogniVM 是面向编程智能体的本地记忆层。"),
    (5.0, 11.0, "Without state transitions, an agent keeps both the old and the new rule.", "没有状态迁移，智能体会同时记住旧规则和新规则。"),
    (11.0, 29.0, "Two sessions confirm Black. A correction switches to Ruff format. A temporary verbose lease expires, restoring the durable choice.", "两个会话确认 Black。纠正切换到 Ruff format。临时 verbose 到期，长期选择恢复。"),
    (29.0, 37.0, "Register: 39/48 exact, 3 contaminated. Public retrieval ties the strongest lexical baseline.", "Register：48 题中 39 题严格正确，污染 3 题。公开检索与最强词法基线持平。"),
    (37.0, 43.0, "Every event keeps its scope and history. The agent receives one inspectable active value.", "每个事件都保留作用域和历史。智能体得到一个可检查的当前值。"),
    (43.0, 48.0, "Run the local demo, inspect the evidence, and keep the limits honest.", "运行本地演示，检查证据，并诚实面对边界。"),
]


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise RuntimeError("imageio-ffmpeg is required to mux audio into the MP4") from exc


def srt_timestamp(seconds: float) -> str:
    millis = round(seconds * 1000)
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def write_subtitles() -> None:
    lines = []
    for index, (start, end, en, zh) in enumerate(SEGMENTS, 1):
        lines.extend(
            [
                str(index),
                f"{srt_timestamp(start)} --> {srt_timestamp(end)}",
                en,
                zh,
                "",
            ]
        )
    SRT.write_text("\n".join(lines), encoding="utf-8")


def synthesize() -> None:
    TEXT.parent.mkdir(parents=True, exist_ok=True)
    # Synthesize each scene independently so narration follows subtitle
    # timestamps. The local default SAPI voice is zh-CN, so speak the Chinese
    # column and retain English text as the first subtitle line.
    with tempfile.TemporaryDirectory(prefix="cognivm-voice-") as td:
        temp_dir = Path(td)
        parts: list[bytes] = []
        params = None
        for index, (start, end, _en, zh) in enumerate(SEGMENTS):
            text_file = temp_dir / f"segment_{index:02d}.txt"
            wav_file = temp_dir / f"segment_{index:02d}.wav"
            text_file.write_text(zh, encoding="utf-8")
            subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(PROMO / "build_audio.ps1"),
                    "-TextFile",
                    str(text_file),
                    "-Output",
                    str(wav_file),
                    "-Rate",
                    "5",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            with wave.open(str(wav_file), "rb") as source:
                current = source.getparams()
                raw = source.readframes(source.getnframes())
            if params is None:
                params = current
            if (
                current.nchannels,
                current.sampwidth,
                current.framerate,
            ) != (params.nchannels, params.sampwidth, params.framerate):
                raise RuntimeError("SAPI returned inconsistent WAV formats")
            target_frames = int(round((end - start) * params.framerate))
            frame_bytes = params.nchannels * params.sampwidth
            raw = raw[: target_frames * frame_bytes]
            raw += b"\x00" * max(0, target_frames * frame_bytes - len(raw))
            parts.append(raw)
        if params is None:
            raise RuntimeError("No narration segments were generated")
        with wave.open(str(WAV), "wb") as output:
            output.setnchannels(params.nchannels)
            output.setsampwidth(params.sampwidth)
            output.setframerate(params.framerate)
            output.writeframes(b"".join(parts))
    TEXT.write_text("\n".join(segment[3] for segment in SEGMENTS), encoding="utf-8")


def mux() -> dict[str, object]:
    if not VIDEO.exists():
        raise FileNotFoundError(VIDEO)
    subtitle_path = str(SRT).replace("\\", "/").replace(":", "\\:")
    fonts_dir = "C\\:/Windows/Fonts"
    style = "FontName=Segoe UI,FontSize=13,PrimaryColour=&H00FFFFFF,OutlineColour=&H90000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=28"
    vf = f"subtitles='{subtitle_path}':fontsdir='{fonts_dir}':force_style='{style}'"
    cmd = [
        ffmpeg_exe(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(VIDEO),
        "-i",
        str(WAV),
        "-vf",
        vf,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-af",
        "apad",
        "-t",
        "48",
        "-movflags",
        "+faststart",
        str(PART),
    ]
    subprocess.run(cmd, check=True)
    if VIDEO.exists():
        VIDEO.unlink()
    PART.replace(VIDEO)
    audio_check = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", str(VIDEO), "-map", "0:a:0", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    if audio_check.returncode != 0:
        raise RuntimeError(f"audio stream failed validation: {audio_check.stderr}")
    cap = __import__("cv2").VideoCapture(str(VIDEO))
    fps = cap.get(__import__("cv2").CAP_PROP_FPS)
    frames = cap.get(__import__("cv2").CAP_PROP_FRAME_COUNT)
    cap.release()
    with wave.open(str(WAV), "rb") as wav:
        source_audio_seconds = wav.getnframes() / wav.getframerate()
    return {
        "video_streams": 1,
        "audio_streams": 1,
        "duration": round(frames / fps, 3) if fps else None,
        "source_audio_seconds": round(source_audio_seconds, 3),
        "bytes": VIDEO.stat().st_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-synthesize", action="store_true")
    args = parser.parse_args()
    write_subtitles()
    if not args.no_synthesize:
        synthesize()
    result = mux()
    print(json.dumps({"video": str(VIDEO), "wav": str(WAV), "srt": str(SRT), **result}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

