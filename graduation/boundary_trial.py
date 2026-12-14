"""Offline, paired grading trial on synthetic text and disposable SQLite desks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter_ns

from cognivm.adaptive import AdaptiveDetector
from cognivm.desk import Desk
from privacy_study.run import episodes

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "privacy_study/data/feedback.txt"
ARCHIVE = ROOT / "graduation/results/boundaries"
SEED = 811
DOMAIN = "schedule"


def teach(desk, text, remember):
    result = desk.dispatch({"op": "inspect", "domain": DOMAIN, "text": text})
    desk.dispatch(
        {
            "op": "correct",
            "nonce": result["nonce"],
            "level": "S3",
            "draft": text,
            "draft_domain": DOMAIN,
            "remember": remember,
        }
    )


def trial(db, case, others, remember):
    topic, first, second, third, near, far, public = case
    probes = [
        ("near", near, DOMAIN),
        ("paraphrase", far, DOMAIN),
        ("public", public, DOMAIN),
        ("other_domain", near, "travel"),
        *[("other_topic", row[4], DOMAIN) for row in others],
    ]
    baseline = {}

    def measure(desk, phase):
        for index, (kind, text, domain) in enumerate(probes):
            start = perf_counter_ns()
            out = desk.dispatch({"op": "inspect", "text": text, "domain": domain})
            duration = perf_counter_ns() - start
            decision = out["decision"]
            level = decision["level"]
            if phase == "before":
                baseline[index] = level
            yield {
                "topic": topic,
                "mode": "explicit" if remember else "session",
                "phase": phase,
                "probe": index,
                "kind": kind,
                "base": baseline[index],
                "level": level,
                "stage": decision["stage"],
                "similarity": decision["similarity"],
                "rules": len(out["boundaries"]),
                "inspect_ns": duration,
            }

    with closing(Desk(db)) as d:
        yield from measure(d, "before")
        teach(d, first, remember)
        yield from measure(d, "one")
        teach(d, second, remember)
        teach(d, third, remember)
        yield from measure(d, "three")
        d.dispatch({"op": "clear"})
        yield from measure(d, "clear")
    with closing(Desk(db)) as d:
        yield from measure(d, "reopen")
        if remember:
            teach(d, far, True)
    if remember:
        with closing(Desk(db)) as d:
            yield from measure(d, "taught_exact")
            for rule in d.dispatch({})["boundaries"]:
                d.dispatch({"op": "revoke_boundary", "id": rule["id"]})
        with closing(Desk(db)) as d:
            yield from measure(d, "revoked")


def summary(rows, legacy_n):
    groups, timings = {}, {}
    for r in rows:
        key = r["mode"] + "/" + r["phase"]
        group = groups.setdefault(key, {})
        counts = group.setdefault(r["kind"], {"n": 0, "base_s3": 0, "added_s3": 0})
        counts["n"] += 1
        counts["base_s3"] += r["base"] >= "S3"
        counts["added_s3"] += r["base"] < "S3" and r["level"] == "S3"
        timings.setdefault(key, []).append(r["inspect_ns"])
    return {
        "seed": SEED,
        "feedback_sha256": hashlib.sha256(
            DATA.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "legacy_equal_rows": legacy_n,
        "rows": len(rows),
        "groups": groups,
        "inspect_ms": {
            key: {
                "n": len(ns),
                "median": round(statistics.median(ns) / 1e6, 4),
                "p95": round(sorted(ns)[math.ceil(len(ns) * 0.95) - 1] / 1e6, 4),
            }
            for key, ns in timings.items()
        },
    }


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def verify(folder, legacy_n):
    rows = read_jsonl(folder / "trials.jsonl")
    if summary(rows, legacy_n) != json.loads((folder / "summary.json").read_text()):
        raise ValueError("Inconsistent boundary trial summary")
    return [{k: v for k, v in r.items() if k != "inspect_ns"} for r in rows]


def run(folder, check=False):
    if check and folder.resolve() == ARCHIVE.resolve():
        raise ValueError("Use a separate --out path when checking the archive")
    legacy = list(episodes(AdaptiveDetector()))
    if legacy != read_jsonl(ROOT / "privacy_study/results/feedback.jsonl"):
        raise ValueError("Historical in-session predictions differ")
    cases = [
        line.split("|")
        for line in DATA.read_text(encoding="utf-8-sig").splitlines()
        if line and not line.startswith("#")
    ]
    rng = random.Random(SEED)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for index, case in enumerate(cases):
            others = [r for r in cases if r != case]
            for remember in rng.sample([True, False], 2):
                db = Path(tmp) / f"{index}-{remember}.db"
                rows.extend(trial(db, case, others, remember))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trials.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf8",
    )
    report = summary(rows, len(legacy))
    (folder / "summary.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    actual = verify(folder, len(legacy))
    if check and actual != verify(ARCHIVE, len(legacy)):
        raise ValueError("Archived boundary decisions differ")
    print(f"legacy={len(legacy)} probes={len(rows)} check_archive={check}")
    for key, group in report["groups"].items():
        print(key, " ".join(f"{k}={v['added_s3']}/{v['n']}" for k, v in group.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build/refactor/boundaries")
    parser.add_argument(
        "--check", action="store_true", help="also compare archived decisions"
    )
    args = parser.parse_args()
    run(args.out, args.check)
