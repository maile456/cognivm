"""Generate offline narration, timed subtitles, and an audio-bearing promo MP4.

The narration uses Windows SAPI voices and the bundled imageio-ffmpeg binary.
No network or cloud service is required. The video is rendered first by
``build_video.py`` and then re-encoded with burned-in subtitles and AAC audio.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PROMO = ROOT / "promo"
VIDEO = PROMO / "promo.mp4"
WAV = PROMO / "voiceover.wav"
SRT = PROMO / "subtitles.srt"
DRAFT = ROOT / "build" / "promo-silent.mp4"

# Timings match the six generated scenes in build_video.py.
SEGMENTS = [
    (0.0, 5.0, "CogniVM is a local memory layer for coding agents.", "CogniVM 是面向编程智能体的本地记忆层。"),
    (5.0, 11.0, "You switched formatters. Why does the old one keep coming back?", "明明换了格式化工具，助手怎么还在用旧的？"),
    (11.0, 14.6, "One use of Black is just an observation.", "第一次用 Black，先记下这次选择。"),
    (14.6, 18.2, "A second session confirms the default.", "下次会话再用，才设为默认。"),
    (18.2, 21.8, "Switch to Ruff. The correction takes effect immediately.", "改用 Ruff，纠正立即生效。"),
    (21.8, 25.4, "Turn on verbose output for one second.", "临时打开详细输出，持续一秒。"),
    (25.4, 29.0, "Verbose output expires. Ruff stays.", "详细输出到期，格式化工具不变。"),
    (29.0, 33.6, "Register matched 39 of 48 simulated checkpoints.", "模拟测试中，四十八次有三十九次完全匹配。"),
    (33.6, 37.0, "Public retrieval tied the best baseline tested.", "公开检索与最强对照持平。"),
    (37.0, 43.0, "Trace each rule to its source. Only the current rule goes into the prompt.", "每条规则都有来源。助手只收到当前生效的规则。"),
    (43.0, 48.0, "Run this command to verify the results locally.", "运行这条命令，就能在本地核对结果。"),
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


def write_subtitles(path: Path) -> None:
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
    path.write_text("\n".join(lines), encoding="utf-8")


def synthesize(path: Path) -> None:
    # Synthesize each scene independently so narration follows subtitle
    # timestamps. The local default SAPI voice is zh-CN, so speak the Chinese
    # column and retain English text as the first subtitle line.
    with tempfile.TemporaryDirectory(prefix="cognivm-voice-", dir=path.parent) as td:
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
                    "1",
                ],
                check=True,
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
            target_frames = round(end * params.framerate) - round(start * params.framerate)
            frame_bytes = params.nchannels * params.sampwidth
            if frame_bytes != 2 or current.nchannels != 1:
                raise RuntimeError("Expected 16-bit mono PCM from SAPI")
            # Discard only leading/trailing silence, never truncate a spoken word.
            samples = np.frombuffer(raw, dtype="<i2")
            active = np.flatnonzero(np.abs(samples.astype(np.int32)) > 40)
            if not active.size:
                raise RuntimeError(f"Silent cue {index + 1}")
            margin = round(params.framerate * 0.06)
            raw = samples[max(0, active[0] - margin):active[-1] + margin + 1].tobytes()
            room = target_frames - round(0.32 * params.framerate)
            tempo = max(1.0, len(raw) / frame_bytes / room * 1.015)
            if tempo > 1.32:
                raise RuntimeError(f"Shorten cue {index + 1} (would need {tempo:.2f}x)")
            if tempo > 1:
                fmt = ["-f", "s16le", "-ar", str(params.framerate), "-ac", "1"]
                raw = subprocess.run([ffmpeg_exe(), "-v", "error", *fmt, "-i", "pipe:0",
                                      "-af", f"atempo={tempo:.6f}", *fmt, "pipe:1"],
                                     input=raw, capture_output=True, check=True).stdout
            lead = round(0.12 * params.framerate)
            tail = target_frames - lead - len(raw) // frame_bytes
            if not raw or tail < 0.10 * params.framerate:
                raise RuntimeError(f"Invalid duration for cue {index + 1}")
            print(f"Cue {index + 1}: {start:.1f}-{end:.1f}s, tempo {tempo:.2f}, tail {tail / params.framerate:.3f}s")
            raw = bytes(lead * frame_bytes) + raw + bytes(tail * frame_bytes)
            parts.append(raw)
        if params is None:
            raise RuntimeError("No narration segments were generated")
        with wave.open(str(path), "wb") as output:
            output.setnchannels(params.nchannels)
            output.setsampwidth(params.sampwidth)
            output.setframerate(params.framerate)
            output.writeframes(b"".join(parts))


def mux(folder: Path, narration: Path) -> dict[str, object]:
    part = folder / VIDEO.name
    style = "FontName=Microsoft YaHei UI,FontSize=13,PrimaryColour=&H00FFFFFF,OutlineColour=&H90000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=19"
    vf = f"subtitles=subtitles.srt:force_style='{style}'"
    cmd = [
        ffmpeg_exe(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(DRAFT),
        "-i",
        str(narration),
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
        "-metadata:s:a:0", "language=zho",
        "-movflags",
        "+faststart",
        str(part),
    ]
    subprocess.run(cmd, cwd=folder, check=True)
    subprocess.run([ffmpeg_exe(), "-v", "error", "-xerror", "-i", str(part),
                    "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"], check=True)
    cap = cv2.VideoCapture(str(part))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT), fps, frames) != (1920, 1080, 24, 1152):
            raise RuntimeError("Expected a 48-second 1080p24 video")
    finally:
        cap.release()
    with wave.open(str(narration), "rb") as wav:
        source_audio_seconds = wav.getnframes() / wav.getframerate()
    if source_audio_seconds != frames / fps:
        raise RuntimeError("Narration length differs from video length")
    return {
        "decoded_video_and_audio": True,
        "duration": round(frames / fps, 3) if fps else None,
        "source_audio_seconds": round(source_audio_seconds, 3),
        "bytes": part.stat().st_size,
    }


def publish(source: Path, target: Path) -> None:
    """Stage beside the target so Windows inherits the public folder's ACL."""
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as staged:
        path = Path(staged.name)
    try:
        shutil.copyfile(source, path)
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-synthesize", action="store_true")
    args = parser.parse_args()
    if not DRAFT.is_file():
        parser.error("Run python promo/build_video.py first")
    with tempfile.TemporaryDirectory(prefix="promo-", dir=DRAFT.parent) as td:
        folder = Path(td)
        write_subtitles(folder / SRT.name)
        narration = WAV if args.no_synthesize else folder / WAV.name
        if not args.no_synthesize:
            synthesize(narration)
        result = mux(folder, narration)
        publish(folder / VIDEO.name, VIDEO)
        publish(folder / SRT.name, SRT)
        if not args.no_synthesize:
            publish(narration, WAV)
    print(json.dumps({"video": str(VIDEO), "wav": str(WAV), "srt": str(SRT), **result}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
