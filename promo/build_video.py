"""Render the silent 1080p draft from local evidence before running build_audio.py."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1920, 1080, 24
BG = (12, 16, 22)
PANEL = (22, 29, 39)
MUTED = (157, 171, 187)
WHITE = (242, 246, 250)
CYAN = (80, 203, 220)
GREEN = (121, 211, 154)
AMBER = (245, 181, 83)
RED = (238, 113, 111)
FONT_REG = 'C:/Windows/Fonts/segoeui.ttf'
FONT_BOLD = 'C:/Windows/Fonts/segoeuib.ttf'


def font(size: int, bold: bool = False):
    path = FONT_BOLD if bold else FONT_REG
    return ImageFont.truetype(path, size)


def evidence():
    rows = []
    for line in (ROOT / 'practical/study/trials.jsonl').read_text(encoding='utf8').splitlines():
        row = json.loads(line)
        if row.get('split') == 'workflow':
            rows.append(row)
    methods = ('Register', 'LastWrite', 'FullContext', 'NaiveRAG')
    trial = {}
    for name in methods:
        r = [row['methods'][name] for row in rows]
        trial[name] = {
            'exact': sum(x['exact'] for x in r),
            'n': len(r),
            'contaminated': sum(x['contaminated'] for x in r),
            'tokens': mean(x['tokens'] for x in r),
        }
    public = [json.loads(line) for line in (ROOT / 'practical/study/long.jsonl').read_text(encoding='utf8').splitlines()]
    held = [r for r in public if r['split'] == 'held']
    all_rows = [json.loads(line) for line in (ROOT / 'practical/study/locomo.jsonl').read_text(encoding='utf8').splitlines()]
    locomo = [r for r in all_rows if r.get('excluded') is None]

    def all5(rows):
        return {
            'n': len(rows),
            **{method: sum(set(r['gold']) <= set(r['results'][method]['rank'][:5]) for r in rows)
               for method in ('StemBM25', 'LatestCue', 'Register')},
        }

    return trial, {'long': all5(held), 'locomo': all5(locomo)}


def base():
    im = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 12), fill=CYAN)
    d.rectangle((0, H - 10, W, H), fill=(20, 27, 35))
    return im


def text(im, xy, s, size=42, fill=WHITE, bold=False, anchor=None):
    ImageDraw.Draw(im).text(xy, s, font=font(size, bold), fill=fill, anchor=anchor)


def pill(im, xy, label, fill=PANEL, fg=WHITE, size=26):
    d = ImageDraw.Draw(im)
    f = font(size, True)
    box = d.textbbox((0, 0), label, font=f)
    w, h = box[2] - box[0] + 34, box[3] - box[1] + 18
    x, y = xy
    d.rounded_rectangle((x, y, x + w, y + h), radius=12, fill=fill)
    d.text((x + 17, y + 9), label, font=f, fill=fg)


def code_line(im, x, y, prompt, result, color=GREEN):
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((x, y, x + 1450, y + 100), radius=14, fill=(18, 23, 31), outline=(52, 69, 83), width=2)
    d.text((x + 28, y + 18), prompt, font=font(30), fill=MUTED)
    d.text((x + 28, y + 55), result, font=font(29, True), fill=color)


def scene_title():
    im = base()
    text(im, (132, 270), 'COGNIVM', 38, CYAN, True)
    text(im, (132, 350), 'Memory that learns\nwhen you correct it.', 84, WHITE, True)
    text(im, (138, 590), 'A local, inspectable memory layer for long-running agents.', 33, MUTED)
    pill(im, (138, 690), 'Python · offline demo · open source', fill=(29, 62, 69), fg=CYAN)
    return im


def scene_pain():
    im = base(); text(im, (120, 130), 'THE EVERYDAY FAILURE', 28, AMBER, True)
    text(im, (120, 205), 'You corrected the agent.\nIt still remembers both choices.', 76, WHITE, True)
    code_line(im, 140, 510, 'memory[formatter]', 'black', RED)
    text(im, (840, 555), 'old rule', 27, MUTED)
    code_line(im, 140, 665, 'memory[formatter]', 'ruff format', GREEN)
    text(im, (840, 710), 'new rule', 27, MUTED)
    text(im, (140, 820), 'The next prompt should see one current decision.', 32, MUTED)
    return im


def scene_results(ev):
    im = base(); d = ImageDraw.Draw(im)
    text(im, (120, 100), 'WHAT THE LOCAL EVIDENCE SAYS', 28, CYAN, True)
    text(im, (120, 155), 'Useful on structured decisions. Not a universal retriever.', 48, WHITE, True)
    trial, public = ev
    text(im, (150, 320), 'Structured developer workflows', 31, MUTED, True)
    rows = [('Register', trial['Register']['exact'], trial['Register']['n'], GREEN), ('LastWrite', trial['LastWrite']['exact'], trial['LastWrite']['n'], AMBER)]
    for j, (name, val, n, color) in enumerate(rows):
        y = 410 + j * 115
        text(im, (160, y), name, 31, WHITE, True)
        d.rounded_rectangle((420, y + 4, 1220, y + 54), radius=9, fill=(34, 44, 55))
        d.rounded_rectangle((420, y + 4, 420 + int(800 * val / n), y + 54), radius=9, fill=color)
        text(im, (1260, y), f'{val}/{n} exact', 30, color, True)
    text(im, (150, 650), 'Public retrieval · All@5', 31, MUTED, True)
    for key, label, y in [('long', 'LongMemEval-S held', 705), ('locomo', 'LoCoMo', 760)]:
        text(im, (150, y), label, 28, WHITE)
        counts = public[key]
        for x, method in zip((525, 940, 1340), ('StemBM25', 'LatestCue', 'Register')):
            text(im, (x, y), f"{method}  {counts[method]}/{counts['n']}", 28, WHITE)
    text(im, (150, 820), 'Register tied LatestCue on both datasets.', 29, AMBER, True)
    return im


def scene_arch():
    im = base(); d = ImageDraw.Draw(im)
    text(im, (120, 105), 'DESIGNED FOR INSPECTION', 28, CYAN, True)
    text(im, (120, 160), 'Events in. One scoped active view out.', 52, WHITE, True)
    boxes = [('event ledger', 160, 440, CYAN), ('correction register', 730, 440, GREEN), ('agent prefix', 1300, 440, AMBER)]
    for label, x, y, color in boxes:
        d.rounded_rectangle((x, y, x + 330, y + 170), radius=16, fill=PANEL, outline=color, width=3)
        text(im, (x + 28, y + 54), label, 30, WHITE, True)
    for x in (500, 1070):
        d.line((x, 525, x + 190, 525), fill=(80, 103, 116), width=5)
        d.polygon([(x + 190, 525), (x + 170, 512), (x + 170, 538)], fill=(80, 103, 116))
    text(im, (160, 760), 'entity', 27, MUTED); text(im, (390, 760), 'slot', 27, MUTED); text(im, (610, 760), 'modality', 27, MUTED); text(im, (900, 760), 'domain', 27, MUTED)
    for x, label in [(160, 'user:self'), (390, 'formatter'), (610, 'real'), (900, 'coding')]: pill(im, (x, 805), label, fill=(29, 62, 69), fg=CYAN, size=23)
    return im


def scene_end():
    im = base(); text(im, (120, 250), 'Try the five-line demo.', 76, WHITE, True)
    text(im, (120, 395), 'Inspect the evidence. Keep the limits honest.', 44, CYAN)
    d = ImageDraw.Draw(im); d.rounded_rectangle((120, 570, 1540, 690), radius=16, fill=(20, 30, 38), outline=CYAN, width=2)
    text(im, (165, 610), 'python -S reproduce.py --memory-verify', 34, WHITE, True)
    text(im, (120, 760), 'github.com/maile456/cognivm', 34, MUTED)
    pill(im, (120, 820), 'Open source · reproducible · local first', fill=(29, 62, 69), fg=CYAN)
    return im


def scene_live(frame_index: int, total_frames: int):
    """Render a moving browser-style state transition, not a title card."""
    im = base()
    d = ImageDraw.Draw(im)
    phase = min(4, int(frame_index / max(total_frames, 1) * 5))
    phase_t = (frame_index % max(total_frames // 5, 1)) / max(total_frames // 5, 1)
    text(im, (120, 100), 'LIVE STATE TRANSITION', 28, CYAN, True)
    text(im, (120, 155), 'One correction. One visible active value.', 52, WHITE, True)
    d.rounded_rectangle((120, 295, 1110, 838), radius=18, fill=(18, 24, 31), outline=(53, 70, 82), width=2)
    text(im, (160, 325), 'event stream', 24, MUTED, True)
    events = [
        ('t=100', 'observe  formatter = black', CYAN),
        ('t=200', 'observe  formatter = black', CYAN),
        ('t=300', 'correct  formatter → ruff format', GREEN),
        ('t=1000', 'temporary output → verbose', AMBER),
        ('t=2000', 'output detail expires', CYAN),
    ]
    for i, (stamp, line, color) in enumerate(events):
        y = 390 + i * 86
        live = i <= phase
        fill = (30, 47, 53) if live else (25, 31, 38)
        d.rounded_rectangle((155, y, 1070, y + 64), radius=9, fill=fill,
                            outline=color if live else (51, 64, 74), width=2)
        text(im, (178, y + 17), stamp, 22, color if live else MUTED, True)
        text(im, (300, y + 16), line, 26, WHITE if live else MUTED, True)
        if live:
            pulse = int(6 + 8 * abs(0.5 - phase_t))
            d.ellipse((1028 - pulse, y + 23 - pulse, 1028 + pulse, y + 23 + pulse), fill=color)
    d.rounded_rectangle((1190, 295, 1800, 838), radius=18, fill=(18, 24, 31), outline=GREEN, width=2)
    text(im, (1230, 325), 'agent prefix', 24, MUTED, True)
    value = ('—', 'black', 'ruff format', 'ruff format', 'ruff format')[phase]
    status = ('1 of 2 sessions', 'confirmed', 'corrected', 'corrected', 'corrected')[phase]
    text(im, (1230, 415), 'formatter', 23, MUTED, True)
    text(im, (1230, 460), value, 42, GREEN if phase >= 2 else CYAN, True)
    text(im, (1230, 531), status, 26, WHITE)
    d.line((1230, 606, 1755, 606), fill=(53, 70, 82), width=2)
    text(im, (1230, 650), 'output detail', 23, MUTED, True)
    text(im, (1230, 702), 'verbose · 1s' if phase == 3 else '—', 34, AMBER if phase == 3 else MUTED, True)
    return im


def render(output: Path, fps: int = FPS):
    trial, public = evidence()
    scenes = [scene_title(), scene_pain(), scene_live, scene_results((trial, public)), scene_arch(), scene_end()]
    durations = [5, 6, 18, 8, 6, 5]
    output.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*'mp4v'), fps, (W, H))
    if not writer.isOpened():
        raise RuntimeError('OpenCV mp4v VideoWriter could not be opened')
    total = sum(durations) * fps
    done = 0
    for index, (scene, seconds) in enumerate(zip(scenes, durations, strict=True)):
        count = seconds * fps
        for local_index in range(count):
            im = scene(local_index, count) if callable(scene) else scene
            frame = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
            # A subtle progress rail makes the otherwise static data cards feel alive.
            shown = frame.copy()
            progress = int(W * (done + 1) / total)
            cv2.rectangle(shown, (0, H - 10), (progress, H), (220, 190, 80), -1)
            writer.write(shown); done += 1
    writer.release()
    cap = cv2.VideoCapture(str(output))
    if not cap.isOpened(): raise RuntimeError('generated MP4 cannot be opened')
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)); rate = cap.get(cv2.CAP_PROP_FPS); cap.release()
    if (width, height) != (W, H) or frames < total - 1 or rate <= 0:
        raise RuntimeError(f'bad video metadata {(frames, width, height, rate)}')
    print(json.dumps({'path': str(output), 'frames': frames, 'fps': rate, 'width': width, 'height': height, 'seconds': frames / rate, 'bytes': output.stat().st_size}, indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, default=ROOT / 'build' / 'promo-silent.mp4')
    p.add_argument('--fps', type=int, default=FPS)
    args = p.parse_args()
    render(args.output, args.fps)
