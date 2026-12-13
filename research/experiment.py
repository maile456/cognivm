"""Execute all selectors and save a machine-replayable trace for each case."""
import argparse
from dataclasses import replace
from datetime import datetime
from importlib.metadata import version
import json
from pathlib import Path
import platform
import random
import sqlite3
from time import perf_counter_ns

from cognivm.evidence import measure, pack
from .controls import highs, greedy
from .data import (BUDGETS, SEEDS, after_edit, make_query, read, sdk_origin,
                   selected, sha, snapshots, tasks)
from .rank import bm25, pager, tfidf

METHODS = ("v1.5.0 L2", "FTS5 BM25", "TF-IDF", "Pair greedy", "HiGHS",
           "nominal", "single", "named", "enumerate", "full")


def run(q, items, fragments, goals, codec, changes, rng):
    methods = list(METHODS)
    rng.shuffle(methods)
    rankers = dict(zip(METHODS[:3], (pager, bm25, tfidf)))
    records = {}
    for name in methods:
        stats = {}
        start = perf_counter_ns()
        if name in rankers:
            s = rankers[name](q, items, fragments, goals)
        elif name == "Pair greedy":
            s = greedy(q)
        elif name == "HiGHS":
            s = highs(q)
        else:
            s = pack(q, variant=name, stats=stats)
        elapsed = perf_counter_ns() - start
        score = measure(q, s)
        files = sorted({t.file for t in q.examples})
        losses = [measure(q, after_edit(q, s, items, [f]))[1] for f in files]
        if min(losses, default=0) != score[0]:
            raise ValueError("file deletion mismatch")
        following = None if changes is None else measure(q, after_edit(q, s, items, changes))[1]
        wire = "".join(fragments[i] for i in selected(q, s))
        if len(wire.encode()) != -score[2]:
            raise ValueError("serialization mismatch")
        records[name] = dict(d=s.definitions, t=s.examples, score=score, edit=losses, next=following,
                             ns=elapsed, tokens=len(codec.encode_ordinary(wire)), **stats)
    for name, r in records.items():
        if name in ("named", "enumerate", "HiGHS") and r["score"] != records["full"]["score"]:
            raise ArithmeticError((name, q, records))
        if r["score"] > records["full"]["score"]:
            raise ArithmeticError(("strictly better feasible solution", name, q, records))
    return {k: records[k] for k in METHODS}


def main(target):
    import tiktoken

    target.mkdir(parents=True, exist_ok=True)
    rng = random.Random(712)
    codec = tiktoken.get_encoding("cl100k_base")
    meta = dict(start=datetime.now().astimezone().isoformat(), sdk=sdk_origin(),
                python=platform.python_version(), system=platform.system(),
                machine=platform.machine(), go=read("go", "version"),
                sqlite=sqlite3.sqlite_version, budgets=BUDGETS, seeds=SEEDS,
                packages={p: version(p) for p in ("numpy", "scipy", "scikit-learn", "tiktoken")},
                sources={})
    count = 0
    path = target / "raw.jsonl"
    with path.open("w", encoding="utf-8", newline="\n") as out:
        corpus = list(snapshots())
        for snapshot in corpus:
            source = snapshot["source"]
            meta["sources"][source] = {k: snapshot[k] for k in ("changes", "external", "raw_sha256")}
            for seed, block, goals in tasks(snapshot):
                base, items, fragments = make_query(snapshot, goals, BUDGETS[0])
                if count == 0:
                    run(base, items, fragments, goals, codec, None, random.Random(0))
                for budget in BUDGETS:
                    q = replace(base, budget=budget)
                    results = run(q, items, fragments, goals, codec, snapshot["changes"], rng)
                    row = dict(source=source, seed=seed, block=block, budget=budget, goals=goals,
                               files=[x["file"] for x in items], sizes=q.definitions,
                               tests=[[x["id"], t.size, t.calls]
                                      for t, x in zip(q.examples, items[len(goals):], strict=True)],
                               results=results)
                    print(json.dumps(row, separators=(",", ":")), file=out)
                    count += 1
            out.flush()
            print(source, count, flush=True)
    meta.update(complete=datetime.now().astimezone().isoformat(), count=count,
                sha256=sha(path.read_bytes()))
    (target / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    from .successor import save
    save(target, list(map(json.loads, path.read_bytes().splitlines())), meta, corpus)
    from . import cooccurrence
    cooccurrence.save(target, meta, corpus)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    main(ap.parse_args().output)
