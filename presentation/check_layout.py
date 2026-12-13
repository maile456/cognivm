"""Static PPT layout gate for the generated defense deck.

python-pptx cannot rasterize slides on this host, so this checker validates the
geometry that would cause the most common visible failures: text outside the
slide, estimated text overflow, and overlapping text boxes. It emits a JSON
record and exits non-zero on a violation.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from pptx import Presentation

EMU_PER_INCH = 914400


def inches(value: int) -> float:
    return value / EMU_PER_INCH


def text_info(shape):
    if not getattr(shape, "has_text_frame", False):
        return None
    value = shape.text.strip()
    if not value:
        return None
    runs = [run for p in shape.text_frame.paragraphs for run in p.runs]
    size_pt = max((run.font.size.pt for run in runs if run.font.size), default=18.0)
    return value, size_pt


def overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def check(path: Path) -> dict:
    prs = Presentation(path)
    slide_w, slide_h = inches(prs.slide_width), inches(prs.slide_height)
    violations = []
    slides = []
    for slide_no, slide in enumerate(prs.slides, 1):
        text_boxes = []
        max_chars = 0
        for shape_no, shape in enumerate(slide.shapes, 1):
            info = text_info(shape)
            if not info:
                continue
            value, size_pt = info
            x, y = inches(shape.left), inches(shape.top)
            w, h = inches(shape.width), inches(shape.height)
            max_chars = max(max_chars, len(value))
            if x < -0.01 or y < -0.01 or x + w > slide_w + .01 or y + h > slide_h + .01:
                violations.append({
                    "slide": slide_no, "shape": shape_no, "kind": "out_of_bounds",
                    "text": value[:80], "box": [x, y, w, h],
                })
            chars_per_line = max(8, int(w * 72 / max(size_pt * .52, 1)))
            lines = sum(max(1, math.ceil(len(line) / chars_per_line))
                        for line in value.splitlines())
            estimated_height = lines * size_pt / 72 * 1.22
            if estimated_height > h + .08:
                violations.append({
                    "slide": slide_no, "shape": shape_no, "kind": "estimated_overflow",
                    "text": value[:80], "estimated_height": round(estimated_height, 3),
                    "height": round(h, 3), "font_pt": size_pt,
                })
            text_boxes.append((shape_no, (x, y, x + w, y + h), value))
        for i, (shape_a, box_a, text_a) in enumerate(text_boxes):
            for shape_b, box_b, text_b in text_boxes[i + 1:]:
                if overlap(box_a, box_b):
                    violations.append({
                        "slide": slide_no, "kind": "text_overlap",
                        "shapes": [shape_a, shape_b],
                        "texts": [text_a[:60], text_b[:60]],
                    })
        slides.append({
            "slide": slide_no,
            "text_boxes": len(text_boxes),
            "max_chars": max_chars,
        })
    try:
        display_path = str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        display_path = path.name
    return {
        "path": display_path,
        "slide_count": len(prs.slides),
        "slide_size": [slide_w, slide_h],
        "violations": violations,
        "slides": slides,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx", nargs="?", default=str(Path(__file__).with_name("thesis_defense.pptx")))
    parser.add_argument("--output", default=str(Path(__file__).with_name("layout_check.json")))
    args = parser.parse_args()
    report = check(Path(args.pptx))
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "slides": report["slide_count"],
        "violations": len(report["violations"]),
        "max_chars": max(item["max_chars"] for item in report["slides"]),
        "report": args.output,
    }, ensure_ascii=False))
    return 1 if report["violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
