"""Paired timings of three independent selections versus a compiled curve."""
import json
from dataclasses import replace
from pathlib import Path
import statistics
import sys
from time import perf_counter_ns

from cognivm.curve import compile_curve
from cognivm.evidence import measure, pack
from .data import BUDGETS
from .report import validate, reconstruct


def run(folder):
    _, rows = validate(folder)
    results = []
    for i in range(0, len(rows), len(BUDGETS)):
        group = rows[i:i + len(BUDGETS)]
        queries = [reconstruct(r) for r in group]
        q = queries[-1]
        if queries != [replace(q, budget=b) for b in BUDGETS]:
            raise ValueError("mismatched groups")
        def single():
            return list(map(pack, queries))
        def batch():
            curve = compile_curve(q)
            return [curve.at(b) for b in BUDGETS]
        result = {k: group[0][k] for k in ("source", "seed", "block")}
        for f in ((single, batch) if len(results) % 2 else (batch, single)):
            start = perf_counter_ns()
            selectors = f()
            result[f.__name__] = perf_counter_ns() - start
            for r, query, s in zip(group, queries, selectors, strict=True):
                if list(measure(query, s)) != r["results"]["HiGHS"]["score"]:
                    raise ValueError((r, s))
            result[f.__name__ + "_masks"] = [[s.definitions, s.examples] for s in selectors]
        results.append(result)
    (folder / "curve.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results),
                                        encoding="utf-8", newline="\n")
    return results


def summary(results):
    return dict(groups=len(results), faster=sum(r["batch"] < r["single"] for r in results),
                **{f + "_median_ms": statistics.median(r[f] for r in results) / 1e6
                   for f in ("single", "batch")})


if __name__ == "__main__":
    print(json.dumps(summary(run(Path(sys.argv[1])))))
