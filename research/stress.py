"""Offline model-boundary and counterexample checks on the frozen traces."""
from dataclasses import replace
from itertools import combinations
import json
from pathlib import Path
import sys

from cognivm.evidence import pack, measure, Selection
from .data import after_edit
from .report import reconstruct, validate


def replay(row):
    q = reconstruct(row)
    items = [{"file": f} for f in row["files"]]
    r = row["results"]["full"]
    chosen = Selection(r["d"], r["t"])
    score = measure(q, chosen)
    files = sorted({t.file for t in q.examples})

    def now(drop):
        return measure(q, after_edit(q, chosen, items, drop))[1]

    single, worst_file = min((now([f]), f) for f in files)
    if single != score[0]:
        raise ValueError("adaptive worst file was missed")
    twice = min((now(pair) for pair in combinations(files, 2)), default=None)
    production = min(now([f]) for f in sorted(set(row["files"][:len(q.definitions)])))
    # An exact duplicate cannot add an independent witness. File-renaming
    # is a bijection, including names outside ASCII. Neither changes scores.
    names = {f: "组" + str(i) for i, f in enumerate(reversed(files))}
    repeated = replace(q, examples=q.examples * 2)
    renamed = replace(q, examples=tuple(replace(t, file=names[t.file]) for t in reversed(q.examples)))
    for other in (repeated, renamed):
        if measure(other, pack(other)) != score:
            raise ValueError("invariance failure")
    return dict(source=row["source"], seed=row["seed"], block=row["block"], budget=q.budget,
                edit=worst_file, single=single, double=twice, production=production,
                next=r["next"], next_nominal=row["results"]["nominal"]["next"],
                domains=len(files), unique=len(q.examples), duplicated=len(repeated.examples),
                tokens=r["tokens"], bytes=-score[2], invariant=True)


def describe(records):
    multi = [r for r in records if r["double"] is not None]
    actual = [r for r in records if r["next"] is not None]
    return dict(n=len(records), invariant=sum(r["invariant"] for r in records),
                one_domain=len(records)-len(multi), multi=len(multi),
                double_below=sum(r["double"] < r["single"] for r in multi),
                production_below=sum(r["production"] < r["single"] for r in records),
                next_cases=len(actual), next_below=sum(r["next"] < r["single"] for r in actual),
                next_beats_nominal=sum(r["next"] > r["next_nominal"] for r in actual),
                next_loses_nominal=sum(r["next"] < r["next_nominal"] for r in actual),
                max_tokens=max(r["tokens"] for r in records),
                max_bytes=max(r["bytes"] for r in records))


if __name__ == "__main__":
    root = Path(sys.argv[1])
    _, rows = validate(root)
    out = [replay(r) for r in rows]
    with (root / "stress.jsonl").open("w", encoding="utf-8", newline="\n") as dest:
        for record in out:
            print(json.dumps(record), file=dest)
    print(json.dumps(describe(out)))
