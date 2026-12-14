"""Compare full retriever and privacy rows, excluding only declared clocks.

Run after reproduce.py --memory and privacy_study.run --run; no external dependencies.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from memeval import public_study
from practical import trials
from privacy_study import run as privacy


def rows(path):
    for line in path.read_bytes().splitlines():
        item = json.loads(line)
        for key in ("results", "methods"):
            for scores in item.get(key, {}).values():
                for clock in ("join_ns", "build_ns", "query_ns", "update_ns", "ns"):
                    scores.pop(clock, None)
        for key in ("predictions", "decisions", "pii"):
            for values in item.get(key, {}).values():
                values.pop()  # final element in each of these arrays is elapsed_ns
        yield item


def compare(ref, fresh):
    if ref.resolve() == fresh.resolve():
        raise ValueError("expected a separate new run")
    a, b = list(rows(ref)), list(rows(fresh))
    deltas = [i for i, pair in enumerate(zip(a, b, strict=True)) if pair[0] != pair[1]]
    return {
        "rows": len(a),
        "differences": len(deltas),
        "first_indices": deltas[:10],
        "fresh_sha256_lf": sha256(
            fresh.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "reference_sha256_lf": sha256(
            ref.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("memory", type=Path)
    parser.add_argument("privacy", type=Path)
    args = parser.parse_args()
    public = args.memory / "public-study"
    structured = args.memory / "structured-replay"
    public_study.verify(public)
    trials.verify(structured)
    privacy.verify(args.privacy)
    report = {}
    for folder, ref, files in (
        (public, public_study.PUBLISHED, ("long", "locomo")),
        (structured, trials.STUDY, ("trials",)),
        (args.privacy, privacy.RESULTS, ("zh", "feedback", "pii", "split", "ci")),
    ):
        for name in files:
            report[name] = compare(ref / f"{name}.jsonl", folder / f"{name}.jsonl")
    print(json.dumps(report, indent=2))
    return int(any(r["differences"] for r in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())
