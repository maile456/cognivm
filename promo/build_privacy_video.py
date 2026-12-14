"""Build a narrated product walkthrough using a live, isolated CogniVM desk."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import wave

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

import build_audio

PROMO = Path(__file__).resolve().parent
ROOT = PROMO.parent
WORK = ROOT / "build" / "privacy_video"
FPS, W, H, FOOT = 24, 1920, 1080, 136
WIDTH, HEIGHT, DPR = 1560, 1010, 1.5
VOICE = PROMO / "privacy_voiceover.wav"
SRT = PROMO / "privacy_demo.srt"
VIDEO = PROMO / "privacy_demo.mp4"
CUES = (
    "开会时一起点饮料，谁愿意公开自己的病史？",
    "先在自己的电脑上，检测这条记忆。",
    "这句话涉及健康信息。确认后，才会保存。",
    "原文留在私密区。公屏摘要，只写少糖的偏好。",
    "核对这句话，再单独授权给饮食推荐。",
    "切到公共屏幕，私密记录和管理面板都收起来了。",
    "现在问一句，下午喝什么？",
    "助手只看到少糖或无糖的建议，没有诊断信息。",
    "想删掉这条记忆？回到私密模式，确认删除。",
    "原文和摘要一起删除。再问一次，已经查不到了。",
)
SECONDS = 5 * len(CUES)


def narration(force=False):
    if force or not VOICE.exists():
        # Use the existing per-cue SAPI alignment and silence checks.
        build_audio.SEGMENTS = [(5*i, 5*i+5, "", line) for i, line in enumerate(CUES)]
        build_audio.synthesize(WORK / VOICE.name)
        build_audio.publish(WORK / VOICE.name, VOICE)
    with wave.open(str(VOICE), "rb") as stream:
        rate = stream.getframerate()
        assert stream.getnchannels() == 1 and stream.getsampwidth() == 2
        assert stream.getnframes() == rate * SECONDS
        levels = []
        for _ in CUES:
            signal = np.frombuffer(stream.readframes(rate*5), dtype="<i2").astype("float64")
            levels.append(round(20*math.log10(np.mean(signal**2)**0.5/32768), 2))
        assert min(levels) > -45, levels
    print("Per-cue voice RMS (dBFS)", levels)
    stamp = build_audio.srt_timestamp
    SRT.write_text("".join(f"{i+1}\n{stamp(i*5)} --> {stamp(i*5+4.9)}\n{line}\n\n"
                           for i, line in enumerate(CUES)).rstrip()+"\n", encoding="utf8", newline="\n")
    return levels


@dataclass
class Shot:
    time: float
    path: Path


def capture():
    browser_path = next((x for x in [os.getenv("CHROMIUM_PATH"), shutil.which("chromium"),
                                    shutil.which("google-chrome"),
                                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                                    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
                         if x and Path(x).is_file()), None)
    service = subprocess.Popen([sys.executable, "-m", "graduation.desk", "--db", ":memory:", "--port", "0"],
                               cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding="utf8")
    shots, clicks, trace, errors = [], [], [], []
    try:
        origin = service.stdout.readline().strip()
        if not origin.startswith("http://127.0.0.1:"):
            raise RuntimeError("The isolated desk did not start")
        origin = origin.rstrip("/")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=browser_path)
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT},
                                    device_scale_factor=DPR, locale="zh-CN")
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(7000)
            page.goto(origin)
            page.locator("#cards .empty").wait_for()

            def take(at):
                assert not shots or shots[-1].time < at
                path = WORK / f"screen-{len(shots):03d}.png"
                page.screenshot(path=path, caret="hide", animations="disabled")
                shots.append(Shot(at, path))

            def click(at, selector, *, save=True):
                el = page.locator(selector)
                el.wait_for()
                b = el.bounding_box()
                clicks.append([at, round(b["x"]+b["width"]*.48), round(b["y"]+b["height"]*.54)])
                with page.expect_response(origin + "/api") as response:
                    el.click()
                r = response.value.json()
                assert response.value.ok, selector
                page.wait_for_function("!pending")
                trace.append({"at": at, "action": selector, "context": r["context"], "count": len(r["cards"]),
                              "level": r.get("decision", {}).get("level"), "visible": r.get("visible"),
                              "removed": r.get("removed"), "residual": r.get("residual")})
                if save:
                    take(at+.06)
                return r

            def type_example(t0, t1):
                page.locator("#example").click()
                text = page.locator("#text").input_value()
                page.locator("#text").fill("")
                b = page.locator("#text").bounding_box()
                clicks.append([t0, round(b["x"]+25), round(b["y"]+29)])
                for i in range(1, len(text)+1):
                    page.locator("#text").fill(text[:i])
                    take(t0 + (t1-t0)*i/len(text))
                return text

            take(0)
            source = type_example(.42, 4.2)
            assert "糖尿病" in source
            inspection = click(6.1, "#inspect")
            assert inspection["decision"]["level"] == "S3" and not inspection["cards"]
            saved = click(11.75, "#consent")
            assert len(saved["cards"]) == 1 and not saved["cards"][0]["granted"]
            shared = click(21.8, "#cards button.primary")
            assert shared["cards"][0]["granted"]
            public = click(26.1, "[data-mode=public_screen]")
            assert not public["cards"] and "糖尿病" not in page.locator("body").inner_text()
            question = type_example(30.15, 31.9)
            answer = click(33.0, "#query")
            assert answer["visible"] == ["优先提供少糖或无糖选项。"]
            assert "糖尿病" not in json.dumps(answer, ensure_ascii=False)
            click(40.6, "[data-mode=private_solo]")
            page.once("dialog", lambda d: d.accept())
            deleted = click(43.3, "#cards button.danger")
            assert (deleted["removed"], deleted["residual"]) == (2, 0)
            click(47.0, "[data-mode=public_screen]")
            page.locator("#text").fill(question)
            take(47.44)
            assert not click(47.9, "#query")["visible"]
            assert not errors, errors
            browser.close()
    finally:
        service.terminate()
        service.wait(timeout=10)
    record = {"db": ":memory:", "mode": "local_rules", "calls": trace, "clicks": clicks,
              "screens": len(shots), "browser_errors": errors}
    (WORK / "capture.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf8")
    print("Captured", len(shots), "real browser states. All workflow assertions passed.", flush=True)
    return shots, clicks


# Time, CSS centre x and y, visible width. The camera follows the live controls
# rather than asking a viewer at the back of the room to read a full desktop.
CAMERA = (
    (0, 780, 347, 1470), (.5, 780, 347, 1470),
    (2.4, 493, 424, 614), (5.9, 493, 424, 608),
    (7.3, 493, 583, 615), (10.9, 493, 600, 612),
    (11.75, 493, 602, 612), (12.75, 780, 330, 1420),
    (13.45, 780, 330, 1420), (15.2, 1080, 508, 610),
    (18.2, 1080, 512, 596), (21.1, 1080, 514, 602),
    (23.75, 1080, 514, 620), (25.65, 780, 325, 1350),
    (27.75, 780, 330, 1430), (30.1, 780, 477, 910),
    (32.8, 780, 480, 896), (34.5, 780, 516, 985),
    (36, 780, 516, 980), (38.5, 780, 516, 968),
    (40.3, 780, 340, 1400), (40.8, 780, 340, 1400),
    (42.6, 1080, 512, 635), (43.3, 1080, 512, 635),
    (44.1, 780, 334, 1395), (45.0, 493, 499, 612),
    (46.05, 493, 499, 612), (47, 780, 346, 1430),
    (47.8, 780, 480, 912), (48.6, 780, 516, 985), (50, 780, 516, 970),
)


def ease(x):
    w = min(1., max(0., x))
    return w*w*(3-2*w)


def follow(keys, t, duration=None):
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            start = a[0] if not duration else max(a[0], b[0]-duration)
            weight = ease((t-start)/(b[0]-start))
            return tuple(x+(y-x)*weight for x, y in zip(a[1:], b[1:]))
    return keys[-1][1:]


def compose(screen, t, clicks):
    cx, cy, width = follow(CAMERA, t)
    height = width*(H-FOOT)/W
    x0 = min(max(0, cx-width/2), WIDTH-width)
    y0 = min(max(0, cy-height/2), HEIGHT-height)
    crop = screen[round(DPR*y0):round(DPR*(y0+height)), round(DPR*x0):round(DPR*(x0+width))]
    frame = np.empty((H, W, 3), dtype="uint8")
    cv2.resize(crop, (W, H-FOOT), dst=frame[:H-FOOT], interpolation=cv2.INTER_LINEAR)
    # A separate lower strip keeps subtitles out of every control and receipt.
    frame[H-FOOT:] = (46, 53, 13)
    cv2.rectangle(frame, (0, H-FOOT), (round(W*t/SECONDS), H-FOOT+4), (169, 218, 109), -1)
    cv2.putText(frame, "CogniVM", (58, H-54), cv2.FONT_HERSHEY_DUPLEX, 1.05,
                (196, 223, 194), 2, cv2.LINE_AA)
    cv2.putText(frame, f"{int(t//5)+1:02d} / 10", (1719, H-55), cv2.FONT_HERSHEY_SIMPLEX,
                .90, (191, 214, 184), 2, cv2.LINE_AA)
    px, py = follow(clicks, t, duration=.82)
    x, y = round((px-x0)*W/width), round((py-y0)*W/width)
    dt = t-max((c[0] for c in clicks if c[0] <= t), default=-1)
    canvas = frame[:H-FOOT]
    if 0 <= dt < .46:
        cv2.circle(canvas, (x, y), int(10+dt*104), (36, 163, 240), 3, cv2.LINE_AA)
    # Hide the pointer between clicks to leave the text unobstructed.
    if min(abs(t-c[0]) for c in clicks) < .85:
        cursor = np.array([[0, 0], [5, 36], [13, 27], [21, 43], [29, 39], [21, 23], [34, 22]]) + [x, y]
        cv2.fillPoly(canvas, [cursor.astype("int32")], (41, 53, 21), cv2.LINE_AA)
        cv2.polylines(canvas, [cursor.astype("int32")], True, (255, 255, 255), 2, cv2.LINE_AA)
    return frame


def produce(levels, shots, clicks):
    ffmpeg = shutil.which("ffmpeg") or build_audio.ffmpeg_exe()
    style = ("FontName=Microsoft YaHei UI,FontSize=12,PrimaryColour=&H00FFFFFF,"
             "BorderStyle=1,Outline=0,Shadow=0,Alignment=2,MarginV=11")
    out = WORK / VIDEO.name
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "pipe:0", "-i", str(VOICE), "-i", str(SRT),
           "-map", "0:v", "-map", "1:a", "-map", "2:s",
           "-vf", f"subtitles={SRT.name}:force_style='{style}'",
           "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-af", "highpass=f=70,volume=6dB,alimiter=limit=0.9:level=false", "-ar", "48000",
           "-c:a", "aac", "-b:a", "128k", "-metadata:s:a:0", "language=zho",
           "-c:s", "mov_text", "-metadata:s:s:0", "language=zho", "-disposition:s:0", "0",
           "-movflags", "+faststart", str(out)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=PROMO) as encoder:
        index = -1
        for frame in range(FPS*SECONDS):
            t = frame/FPS
            if index+1 < len(shots) and t >= shots[index+1].time:
                index += 1
                screen = cv2.imread(str(shots[index].path))
            encoder.stdin.write(memoryview(compose(screen, t, clicks)))
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg encoding failed")
    subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(out), "-map", "0:v", "-map", "0:a",
                    "-f", "null", "-"], check=True)
    stream_info = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height,pix_fmt,duration,nb_frames,sample_rate",
         "-of", "json", str(out)]))["streams"]
    v, a, s = stream_info
    assert (v["codec_name"], v["width"], v["height"], int(v["nb_frames"])) == ("h264", W, H, FPS*SECONDS)
    assert a["codec_name"] == "aac" and abs(float(a["duration"])-SECONDS) < .04
    assert s["codec_name"] == "mov_text"
    cap = cv2.VideoCapture(str(out))
    try:
        samples = []
        for sec in (0.1, 3.5, 8.5, 13, 17, 22.7, 27, 31.7, 34.5, 37, 42.8, 45.5, 49):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(sec*FPS))
            ok, image = cap.read()
            assert ok
            assert (image[H-FOOT+15:, 270:1650, 1] > 190).sum() > 1000, "Missing hard subtitles"
            cv2.imwrite(str(WORK/f"frame-{sec}.png"), image)
            samples.append(cv2.resize(image, (600, 338), interpolation=cv2.INTER_AREA))
        samples += [np.zeros_like(samples[-1])]*(len(samples)%2)
        cv2.imwrite(str(WORK/"contact.jpg"), np.vstack([np.hstack(samples[i:i+2]) for i in range(0, len(samples), 2)]))
    finally:
        cap.release()
    build_audio.publish(out, VIDEO)
    result = {"streams": stream_info, "source_voice_dbfs": levels, "decode": "pass",
              "video_sha256": hashlib.sha256(VIDEO.read_bytes()).hexdigest(),
              "workflow": json.loads((WORK/"capture.json").read_text(encoding="utf8"))}
    (PROMO / "privacy_validation.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    print("Verified H.264, Mandarin AAC, embedded and burned-in subtitles.", VIDEO, VIDEO.stat().st_size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice", action="store_true", help="Re-synthesize Mandarin cues with Windows SAPI")
    parser.add_argument("--voice-only", action="store_true")
    parser.add_argument("--capture-only", action="store_true")
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    levels = narration(args.voice)
    if args.voice_only:
        return
    shots, clicks = capture()
    if not args.capture_only:
        produce(levels, shots, clicks)


if __name__ == "__main__":
    main()
