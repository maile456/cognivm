"""Detect accidental edits to frozen tables and their input logs."""
import hashlib
from pathlib import Path

FILES = ("raw.jsonl", "curve.jsonl", "stress.jsonl", "resolved.jsonl", "manifest.json", "TABLES.md",
         "cooccurrence.jsonl", "COOCCURRENCE.md")


def checksums(root: Path):
    rows = []
    for name in FILES:
        content = (root / name).read_bytes().replace(b"\r\n", b"\n")
        rows.append(f"{hashlib.sha256(content).hexdigest()}  {name}\n")
    return "".join(rows)


def verify(root: Path):
    if (root / "SHA256SUMS").read_text(encoding="ascii") != checksums(root):
        raise ValueError("altered result files or checksum list")


def seal(root: Path):
    with (root / "SHA256SUMS").open("x", encoding="ascii", newline="\n") as f:
        f.write(checksums(root))
