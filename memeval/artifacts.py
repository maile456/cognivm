"""Identity checks on experiment traces. Allow only clock readings to change."""
from hashlib import sha256
import json
from pathlib import Path

from .metrics import load

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED = ROOT / "memeval/results"
FILES = ("main", "dense", "locomo", "locomo_dense", "certificates", "boundaries",
         "ceilings", "sensitivity", "continuous", "minilm", "distilbert", "stress", "windows")
CLOCKS = {"started", "ended", "elapsed_ns", "full_serial_ns", "inference_ns",
          "build_ns", "query_ns", "ns"}


def sources(root):
    for name in FILES:
        yield root / (name+".jsonl")
    base = ROOT/"research/records" if root.resolve() == PUBLISHED else root
    for name in ("dev-v0", "dev-grid"):
        yield base / (name+".jsonl")


def manifest(root):
    return {file.name: sha256(file.read_bytes()).hexdigest() for file in sources(root)}


def check_manifest(root):
    if json.loads((root/"sha256.json").read_text(encoding="utf-8")) != manifest(root):
        raise ValueError("raw file manifest mismatch")


def strip(obj):
    if isinstance(obj, list):
        return [strip(x) for x in obj]
    if isinstance(obj, dict):
        return {k: strip(v) for k, v in obj.items() if k not in CLOCKS}
    return obj


def compare(root):
    check_manifest(PUBLISHED)
    counts = {}
    for a,b in zip(sources(root), sources(PUBLISHED), strict=True):
        actual, original = load(a), load(b)
        for i,(item,ref) in enumerate(zip(actual, original, strict=True), 1):
            if strip(item) != strip(ref):
                raise ValueError(f"non-timing difference in {a.name} row {i}")
        counts[a.name] = len(actual)
    return counts
