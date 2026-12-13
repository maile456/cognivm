"""LoCoMo text-only session retrieval using all-MiniLM-L6-v2 on CPU.

Each dialogue has one turn matrix, reused across its eligible questions.
Only the first eligible question in each dialogue carries build_ns. Each
query_ns covers question encoding, cosine similarities and session ranking.
Model loading, warm-up and dataset projection are excluded.
"""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from . import dense, locomo
from .protocol import all_at


def build(encoder, sessions):
    """Index both speakers' turns in the exact frozen text projection."""
    import torch

    positions = [i for i, session in enumerate(sessions) for _ in session]
    vectors = torch.stack(encoder.encode([text for session in sessions for text in session]))

    def rank(question):
        scores = torch.mv(vectors, encoder.encode([question])[0]).tolist()
        return dense.order(scores, positions, len(sessions))

    return rank


def records(encoder, samples):
    for sample, item in enumerate(samples):
        sessions, locations = locomo.project(item["conversation"])
        start = perf_counter_ns()
        rank = build(encoder, sessions)
        build_ns = perf_counter_ns() - start
        for question, qa in enumerate(item["qa"]):
            gold, reason = locomo.label(qa, locations)
            if reason:
                continue
            start = perf_counter_ns()
            order = rank(qa["question"])
            elapsed = perf_counter_ns() - start
            yield dict(sample=sample, question=question, category=qa["category"],
                       gold=gold, sessions=len(sessions), rank=order,
                       build_ns=build_ns, query_ns=elapsed)
            build_ns = 0


def check(rows, reference):
    """Match the frozen eligible question set, order, labels and session counts."""
    fields = ("sample", "question", "category", "gold", "sessions")
    previous = None
    for row, ref in zip(rows, (r for r in reference if r["excluded"] is None), strict=True):
        if any(row[k] != ref[k] for k in fields):
            raise ValueError("LoCoMo evidence projection differs")
        if (any(type(p) is not int for p in row["rank"]) or
                sorted(row["rank"]) != list(range(ref["sessions"]))):
            raise ValueError("invalid session rank")
        b, q = row["build_ns"], row["query_ns"]
        if (type(b) is not int or type(q) is not int or b < 0 or q <= 0 or
                (b > 0) != (previous != row["sample"])):
            raise ValueError("invalid build or query time")
        previous = row["sample"]


def verify(folder):
    rows = [json.loads(line) for line in (folder / "locomo_dense.jsonl").read_bytes().splitlines()]
    check(rows, locomo.verify(folder / "locomo.jsonl"))
    return rows


def summary(rows):
    return dict(n=len(rows), **{
        f"all{k}": sum(all_at(r["rank"], r["gold"], k) for r in rows) for k in (3, 5, 10)})


def report(rows):
    def groups(key):
        return {i: summary([r for r in rows if r[key] == i]) for i in sorted({r[key] for r in rows})}
    return dict(model=dense.MODEL, revision=dense.REVISION, corpus_sha256=locomo.SHA256,
                all=summary(rows), by_dialogue=groups("sample"), by_category=groups("category"),
                build_ns=sum(r["build_ns"] for r in rows), query_ns=sum(r["query_ns"] for r in rows),
                query_median_ns=median(r["query_ns"] for r in rows))


def run(folder):
    locomo.verify(folder / "locomo.jsonl")
    path = folder / "locomo_dense.jsonl"
    if path.exists():
        raise FileExistsError(path)
    samples = locomo.corpus()
    encoder = dense.Dense(threads=2)
    encoder.encode(["Warm up the encoder."])
    rows = list(records(encoder, samples))
    check(rows, locomo.verify(folder / "locomo.jsonl"))
    with path.open("x", encoding="utf-8", newline="\n") as dest:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", action="store_true", help="check saved rankings offline")
    args = parser.parse_args()
    if not args.verify:
        run(args.folder)
    print(json.dumps(report(verify(args.folder)), sort_keys=True))
