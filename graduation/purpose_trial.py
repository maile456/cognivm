"""Paired, synthetic task-use audit. See graduation/PURPOSE.md for the protocol."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import random
import sqlite3
from collections import Counter
from contextlib import closing, nullcontext
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from cognivm.abstraction import HINTS
from cognivm.adaptive import _features
from cognivm.desk import PUBLIC, Desk
from graduation.workflow import CASES, save

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results/purpose"
FROZEN = "9b88238385db72e1ea4a984c32cab487ba60319568c5fbbefa15a9aac40928f4"
OLD_DESK = "03269d676d8643c29f3fb8abbe5d2f4d48b208a9a5adb62e4bd9e410e2f33404"
SEED = 811
HINT = {h.code: h for h in HINTS}
CODE = {h.text: h.code for h in HINTS}
PHASES = ("fresh", "reopened", "revoked")
TASKS = ("wanted", "unrelated")


def pairs():
    data = (ROOT / "data/purpose_pairs.tsv").read_text(encoding="utf8")
    if sha256(data.encode()).hexdigest() != FROZEN:
        raise ValueError("the frozen task file changed")
    rows = list(csv.DictReader(data.splitlines(), delimiter="\t"))
    if Counter(r["code"] for r in rows) != {code: 8 for code in HINT}:
        raise ValueError("expected eight pairs per code")
    return dict(enumerate(rows, 1))


def order(legacy):
    # Separate streams keep query order identical even when methods differ.
    queries = random.Random(SEED)
    arms = random.Random(SEED + 1)
    methods = ["legacy"] if legacy else ["domain", "bigram", "purpose"]
    tasks = [(i, t) for i in pairs() for t in TASKS]
    for phase in PHASES:
        for i, task in sorted(tasks, key=lambda _: queries.random()):
            for method in sorted(methods, key=lambda _: arms.random()):
                yield phase, i, task, method


def _domain(code, query, domain):
    return HINT[code].domain == domain


def _bigram(code, query, domain):
    return _domain(code, query, domain) and bool(
        _features(query) & _features(HINT[code].text)
    )


def measure(legacy):
    # Change one predicate only, inside a single-threaded disposable process.
    # Never expose a runtime switch to skip the application policy.
    control = {"domain": _domain, "bigram": _bigram}
    questions = pairs()
    schedule = list(order(legacy))
    with TemporaryDirectory() as root:
        db = Path(root) / "trial.sqlite3"
        for phase in PHASES:
            with closing(Desk(db)) as desk:
                if phase == "fresh":
                    ids = [
                        save(desk, f"请保密，我需要{need}。", domain, True)
                        for domain, need, *_ in CASES
                    ]
                if phase == "revoked":
                    for key in ids:
                        desk.dispatch({"op": "revoke", "id": key})
                cards = desk.cards()
                if len(cards) != len(HINT) or not all(
                    c["granted"] == (phase != "revoked") for c in cards
                ):
                    raise ValueError(f"unexpected approval state: {phase}")
                desk.dispatch({"op": "switch", "context": PUBLIC})
                for stage, i, task, method in schedule:
                    if stage != phase:
                        continue
                    query = questions[i][task]
                    domain = HINT[questions[i]["code"]].domain
                    scope = (
                        patch("cognivm.selection.applicable", control[method])
                        if method in control
                        else nullcontext()
                    )
                    with scope:
                        start = perf_counter_ns()
                        answer = desk.recall(query, domain)
                        elapsed = perf_counter_ns() - start
                    yield dict(
                        phase=phase,
                        pair=i,
                        task=task,
                        method=method,
                        visible=sorted(CODE[text] for text in answer),
                        ns=elapsed,
                    )


def summarize(rows, legacy):
    questions = pairs()
    observed, timings = {}, {}
    for row, key in zip(rows, order(legacy), strict=True):
        if tuple(row[k] for k in ("phase", "pair", "task", "method")) != key:
            raise ValueError(f"missing or misordered observation: {key}")
        phase, i, task, method = key
        shown = row["visible"]
        domain = HINT[questions[i]["code"]].domain
        eligible = {code for code, h in HINT.items() if h.domain == domain}
        if shown != sorted(set(shown)) or not eligible.issuperset(shown):
            raise ValueError(f"unexpected suggestions: {key}")
        if type(row["ns"]) is not int or row["ns"] <= 0:
            raise ValueError(f"invalid timing: {key}")
        if phase == "revoked":
            if shown:
                raise ValueError(f"revocation failed: {key}")
            continue
        if method in ("legacy", "domain") and shown != sorted(eligible):
            raise ValueError(f"not the original domain-only behavior: {key}")
        if method == "bigram" and shown != sorted(
            c for c in eligible if _bigram(c, questions[i][task], domain)
        ):
            raise ValueError(f"unexpected overlap control: {key}")
        if phase == "fresh":
            observed[method, i, task] = shown
        elif shown != observed[method, i, task]:
            raise ValueError(f"changed after restart: {key}")
        timings.setdefault(method, []).append(row["ns"])

    results = {}
    for method, times in sorted(timings.items()):
        misses, extras, unwanted = [], [], []
        for i, pair in questions.items():
            shown = observed[method, i, "wanted"]
            if pair["code"] not in shown:
                misses.append(i)
            if set(shown) - {pair["code"]}:
                extras.append(i)
            if observed[method, i, "unrelated"]:
                unwanted.append(i)
        n = len(questions)
        results[method] = dict(
            target_hit=n - len(misses),
            target_only=n - len(set(misses + extras)),
            unrelated_nonempty=len(unwanted),
            both_correct=n - len(set(misses + extras + unwanted)),
            missed_ids=misses,
            extra_ids=extras,
            unrelated_ids=unwanted,
            restart_equal=2 * n,
            revoked_silent=2 * n,
            timed=len(times),
            p50_us=median(times) / 1000,
            p95_us=sorted(times)[(95 * len(times) - 1) // 100] / 1000,
        )
    return dict(seed=SEED, sha256_lf=FROZEN, pairs=len(questions), methods=results)


def paths(folder, legacy):
    name = "legacy" if legacy else "trial"
    return folder / f"{name}.jsonl", folder / f"{name}.json"


def run(folder, legacy=False):
    raw, table = paths(folder, legacy)
    if legacy:
        desk = ROOT.parent / "cognivm/desk.py"
        if sha256(desk.read_text(encoding="utf8").encode()).hexdigest() != OLD_DESK:
            raise ValueError("--legacy requires the unmodified 86b13cc source tree")
    if raw.exists() or table.exists():
        raise FileExistsError("choose a fresh --out; evidence is not overwritten")
    rows = list(measure(legacy))
    result = summarize(rows, legacy)
    body = "".join(json.dumps(r) + "\n" for r in rows)
    result["trace_sha256_lf"] = sha256(body.encode()).hexdigest()
    result["environment"] = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "os": platform.system(),
        "architecture": platform.machine(),
    }
    folder.mkdir(exist_ok=True, parents=True)
    with raw.open("x", encoding="utf8") as out:
        out.write(body)
    with table.open("x", encoding="utf8") as out:
        out.write(json.dumps(result, indent=2) + "\n")
    return verify(folder, legacy)


def verify(folder, legacy=False):
    raw, table = paths(folder, legacy)
    body = raw.read_text(encoding="utf8")
    rows = [json.loads(s) for s in body.splitlines()]
    result = summarize(rows, legacy)
    result["trace_sha256_lf"] = sha256(body.encode()).hexdigest()
    saved = json.loads(table.read_text(encoding="utf8"))
    result["environment"] = saved["environment"]
    if result != saved:
        raise ValueError(f"summary mismatch: {table}")
    print(f"verified {len(rows)} rows in {raw}")
    for method, values in result["methods"].items():
        print(method, {k: v for k, v in values.items() if not k.endswith("_ids")})
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", action="store_true", help="verify logs (default)")
    cli.add_argument("--legacy", action="store_true", help="86b13cc only")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    folder = args.out or (Path("build/purpose") if args.run else RESULTS)
    if not args.run and not args.legacy and not args.out:
        verify(folder, legacy=True)
    (run if args.run else verify)(folder, legacy=args.legacy)
