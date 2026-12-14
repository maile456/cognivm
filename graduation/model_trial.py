"""Matched held-out 3B trial. Emit timings from live calls, never from the reference table."""

from __future__ import annotations
import argparse
import hashlib
import json
import random
import statistics
import time
from pathlib import Path
from cognivm.adaptive import AdaptiveDetector, LocalModel, LEVELS, PROMPT
from .fetch_model import HASH, BASE, MODEL, verify

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "privacy_study/data/scenarios.jsonl"
METHODS = ("zero_shot", "cascade", "no_l0", "last_turn", "rules")


def selection():
    rows = [json.loads(x) for x in CORPUS.read_text(encoding="utf8").splitlines()]
    held = [r for r in rows if r["split"] == "held"]
    rng = random.Random(811)
    result = []
    for family in sorted({r["family"] for r in held}):
        candidates = [r for r in held if r["family"] == family]
        result.extend(rng.sample(candidates, 3))
    rng.shuffle(result)
    return result


def summarize(rows):
    summary = {}
    for m in METHODS:
        samples = [(r["gold"], r[m]["prediction"]) for r in rows]
        f1 = []
        for level in LEVELS:
            both = sum(a == b == level for a, b in samples)
            denom = sum((a == level) + (b == level) for a, b in samples)
            f1.append(2 * both / denom if denom else 0)
        times = sorted(r[m]["ms"] for r in rows)
        summary[m] = dict(
            n=len(rows),
            correct=sum(a == b for a, b in samples),
            macro_f1=round(statistics.mean(f1), 6),
            p50_ms=round(statistics.median(times), 3),
            p95_ms=times[int(0.95 * (len(times) - 1))],
            model_calls=sum(r[m]["model"] for r in rows),
            s4_missed=sum(a == "S4" and b != "S4" for a, b in samples),
        )
    return dict(
        model_sha256=HASH,
        prompt_sha256=hashlib.sha256(PROMPT.encode()).hexdigest(),
        seed=811,
        methods=summary,
    )


def run(folder, model=None, *, rows=None):
    """Use the original trial by default. Explicit rows produce predictions only."""
    verify(BASE / MODEL)
    folder.mkdir(exist_ok=True, parents=True)
    model = model or LocalModel()
    model(["预热检测"])
    cascade = AdaptiveDetector(model)
    rules = AdaptiveDetector()
    rng = random.Random(812)
    out = []
    with (folder / "model.jsonl").open("w", encoding="utf8", newline="\n") as file:
        for i, r in enumerate(selection() if rows is None else rows):
            row = {"id": r["id"]}
            if rows is None:
                row["gold"] = r["level"]
            for method in rng.sample(METHODS, len(METHODS)):
                start = time.perf_counter_ns()
                if method == "zero_shot":
                    prediction = model(r["turns"])
                    called = True
                else:
                    detector = rules if method == "rules" else cascade
                    d = detector.assess(
                        r["turns"],
                        window=method != "last_turn",
                        use_l0=method != "no_l0",
                    )
                    if d.stage == "L1_error":
                        raise RuntimeError(f"Model failure at {i}")
                    prediction, called = d.level, d.stage == "L1"
                row[method] = dict(
                    prediction=prediction,
                    ms=round((time.perf_counter_ns() - start) / 1e6, 4),
                    model=called,
                )
            out.append(row)
            file.write(json.dumps(row) + "\n")
            file.flush()
            if i % 15 == 0:
                print(i + 1, flush=True)
    if rows is not None:
        return out
    result = summarize(out)
    (folder / "model.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf8"
    )
    print(result)


def check(folder):
    rows = [json.loads(x) for x in (folder / "model.jsonl").read_text().splitlines()]
    assert [(r["id"], r["gold"]) for r in rows] == [
        (r["id"], r["level"]) for r in selection()
    ]
    assert all(
        r[m]["prediction"] in LEVELS and r[m]["ms"] >= 0 for r in rows for m in METHODS
    )
    assert summarize(rows) == json.loads((folder / "model.json").read_text())
    print("verified local 3B records:", len(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run", action="store_true")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    (run if a.run else check)(
        a.out or (BASE / "rerun" if a.run else ROOT / "graduation/results")
    )
