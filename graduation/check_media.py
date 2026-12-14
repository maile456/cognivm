"""Offline acceptance of the Chinese defense deck and narrated recording.

Run ``python -B -S -m graduation.check_media`` at the repository root.
Only the Python standard library and local FFmpeg/ffprobe binaries are used.
"""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
import posixpath
from pathlib import Path
import re
import shutil
import subprocess
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def links(package, part):
    """Read OPC targets relative to the part, never dereference URLs."""
    folder, name = posixpath.split(part)
    rels = ET.fromstring(package.read(f"{folder}/_rels/{name}.rels"))
    result = {}
    for link in rels:
        require(link.get("TargetMode") != "External", f"External dependency in {part}")
        target = posixpath.normpath(posixpath.join(folder, link.attrib["Target"])).lstrip("/")
        require(target in package.namelist(), f"Missing {target} referenced by {part}")
        result[link.attrib["Id"]] = (link.attrib["Type"].split("/")[-1], target)
    return result


def text(node):
    return "".join(run.text or "" for run in node.findall(".//{*}t")).strip()


def deck(folder):
    script = (folder / "PRIVACY_NOTES.md").read_text(encoding="utf-8-sig")
    sections = re.split(r"(?m)^## (\d+)\. ([^\n]+)\n", script)[1:]
    require(sections[::3] == [str(i) for i in range(1, 17)], "Expected 16 numbered script sections")
    with ZipFile(folder / "privacy_defense.pptx") as z:
        require(z.testzip() is None, "Corrupt PPTX entry")
        names = z.namelist()
        require(len(names) == len(set(names)), "Duplicate PPTX part")
        require("[Content_Types].xml" in names and "_rels/.rels" in names, "Missing OPC root")
        root = ET.fromstring(z.read("ppt/presentation.xml"))
        size = root.find("{*}sldSz")
        require(size is not None and int(size.get("cx")) * 9 == int(size.get("cy")) * 16,
                "Expected a 16:9 canvas")
        index = links(z, "ppt/presentation.xml")
        order = [index[s.attrib[REL + "id"]] for s in root.findall("{*}sldIdLst/{*}sldId")]
        require(len(order) == len(set(order)) == 16, "Expected 16 distinct ordered slides")
        sources_seen, tables, screenshots = set(), [], []
        for i, (kind, part) in enumerate(order, 1):
            require(kind == "slide", f"Invalid slide reference {i}")
            page = ET.fromstring(z.read(part))
            refs = links(z, part)
            slides_notes = [t for k, t in refs.values() if k == "notesSlide"]
            require(len(slides_notes) == 1 and slides_notes[0] not in sources_seen,
                    f"Missing or reused notes on slide {i}")
            note = slides_notes[0]
            sources_seen.add(note)
            require(("slide", part) in links(z, note).values(), f"Wrong notes reference on slide {i}")
            titles = [text(s) for s in page.findall(".//{*}sp")
                      if s.find("{*}nvSpPr/{*}cNvPr").get("name") == "Title"]
            expected = sections[3*i-2]
            require(len(titles) == 1 and titles[0] and (titles[0] == expected or
                    (i == 16 and expected == "总结与致谢")), f"Title mismatch on slide {i}")
            notes = ET.fromstring(z.read(note))
            paragraphs = [text(p) for p in notes.findall(".//{*}p") if text(p)]
            speech, sep, citations = sections[3*i-1].strip().partition("\n\n核对依据为 ")
            refs_md = re.findall(r"`([^`]+)`", citations)
            require(sep and refs_md and paragraphs == ["Notes", speech, "Sources", *refs_md],
                    f"Spoken text or citations differ on slide {i}")
            if page.findall(".//{*}tbl"):
                tables.append(i)
            for img in page.findall(".//{*}blip"):
                typ, path = refs[img.attrib[REL + "embed"]]
                require(typ == "image" and z.read(path).startswith(b"\x89PNG\r\n\x1a\n"),
                        f"Missing PNG on slide {i}")
                screenshots.append(i)
        require(screenshots == [5, 6], "Both desk screenshots must be embedded")
        require(tables == [3, 4, *range(7, 16)], "Missing or moved editable evidence tables")
    return {"slides": len(order), "matching_scripts": len(sources_seen),
            "screenshots": screenshots, "native_tables_on": tables}


def parse_srt(data):
    stamp = r"(\d{2}):([0-5]\d):([0-5]\d),(\d{3})"

    def milliseconds(parts):
        h, m, s, ms = map(int, parts)
        return ((h * 60 + m) * 60 + s) * 1000 + ms

    cues = []
    for i, block in enumerate(re.split(r"\n[ \t]*\n+", data.replace("\r\n", "\n").strip()), 1):
        lines = block.splitlines()
        require(len(lines) >= 3 and lines[0] == str(i), f"Malformed SRT cue {i}")
        match = re.fullmatch(stamp + r" --> " + stamp, lines[1])
        require(match, f"Invalid SRT timecode {i}")
        start, end = milliseconds(match.groups()[:4]), milliseconds(match.groups()[4:])
        phrase = "\n".join(lines[2:]).strip()
        require((not cues or start >= cues[-1][1]) and start < end <= 50_000 and phrase,
                f"Overlapping, empty or out-of-range SRT cue {i}")
        cues.append((start, end, phrase))
    require(len(cues) == 10 and cues[0][0] == 0 and cues[-1][1] == 49_900, "Incomplete captions")
    return cues


def run(exe, *args):
    if not shutil.which(exe):
        raise ValueError(f"Missing local executable {exe}. Supply --ffmpeg and --ffprobe paths.")
    proc = subprocess.run([exe, "-v", "error", *args], capture_output=True, timeout=300)
    if proc.returncode or proc.stderr.strip():
        raise ValueError(f"{exe} failed ({proc.returncode}): {proc.stderr.decode('utf8', 'replace')[:600]}")
    return proc.stdout


def movie(folder, ffmpeg, ffprobe):
    path = folder / "privacy_demo.mp4"
    reference = json.loads((folder / "privacy_validation.json").read_bytes())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    require(digest == reference["video_sha256"], "Video SHA-256 differs from privacy_validation.json")
    streams = json.loads(run(ffprobe, "-show_streams", "-of", "json", str(path)))["streams"]
    tracks = {s["codec_type"]: s for s in streams}
    require(len(streams) == 3 and set(tracks) == {"video", "audio", "subtitle"}, "Invalid track set")
    for stream in reference["streams"]:
        actual = tracks[stream["codec_type"]]
        for field, expected in stream.items():
            require(actual.get(field) == expected, f"Unexpected {stream['codec_type']} {field}")
    video, audio, sub = tracks["video"], tracks["audio"], tracks["subtitle"]
    require((video["codec_name"], video["width"], video["height"], video["pix_fmt"]) ==
            ("h264", 1920, 1080, "yuv420p") and int(video["nb_frames"]) == 1200, "Unexpected video format")
    require(audio["codec_name"] == "aac" and sub["codec_name"] == "mov_text", "Missing speech or caption track")
    require(all(abs(float(t["duration"]) - 50) < .05 for t in (video, audio)), "A/V duration mismatch")
    cues = parse_srt((folder / "privacy_demo.srt").read_text(encoding="utf-8-sig"))
    source = ["-nostdin", "-xerror", "-i", str(path)]
    embedded = run(ffmpeg, *source, "-map", "0:s:0", "-f", "srt", "pipe:1")
    require(parse_srt(embedded.decode("utf-8-sig")) == cues, "Embedded captions disagree with sidecar")
    # One pass decodes the entire video and audio. Null muxer emits no data.
    pcm = run(ffmpeg, *source, "-map", "0:v:0", "-f", "null", "pipe:1",
              "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1")
    samples = array("h", pcm)
    if sys.byteorder == "big":
        samples.byteswap()
    require(abs(len(samples) / 8000 - 50) < .05, "Truncated decoded audio")
    for i, (start, end, _) in enumerate(cues, 1):
        # A level check is not a speech transcript or human intelligibility test.
        require(sum(abs(x) > 256 for x in samples[start*8:end*8]) >= 400,
                f"No sustained audio during cue {i}")
    return {"sha256": digest, "seconds": float(video["duration"]), "frames": int(video["nb_frames"]),
            "matching_cues": len(cues), "audio_in_all_cues": True, "full_decode": "pass"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    try:
        result = {"presentation": deck(ROOT / "presentation"),
                  "video": movie(ROOT / "promo", args.ffmpeg, args.ffprobe)}
    except (OSError, BadZipFile, ET.ParseError, ValueError, KeyError, IndexError, TypeError,
            AttributeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Media verification failed: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
