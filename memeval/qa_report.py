"""Aggregate forced-span diagnostics, preserving question-level pairing."""
from statistics import mean
from pathlib import Path
import json
import sys

from .answers import PROBES
from .metrics import read, load
from .reader import names


def validate(root, name, rows):
    cases = load(root / (name + ".jsonl"))
    for case, row in zip(cases, rows, strict=True):
        if case["id"] != row["id"] or tuple(case["scores"]) != PROBES:
            raise ValueError("inconsistent reader cases")
        for r in case["scores"].values():
            value = 2 * r["hits"]/r["total"] if r["total"] else 1.0
            if (r["f1"] != value or not 0 <= value <= 1 or r["exact"] not in (0, 1)
                    or (r["exact"] and value != 1) or len(r["prediction_sha256"]) != 64):
                raise ValueError("invalid exact/F1")
    return cases


def summarize(cases):
    return {m: dict(f1=mean(c["scores"][m]["f1"] for c in cases),
                    exact=sum(c["scores"][m]["exact"] for c in cases)) for m in PROBES}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    rows = read(root)
    for name in names():
        cases = validate(root, name, rows)
        print(name, len(cases), json.dumps(summarize(cases)))
