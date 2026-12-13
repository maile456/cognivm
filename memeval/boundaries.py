"""Measure the least mixture required to displace one of the top five sessions."""
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

from cognivm.stability import switch_boundary
from . import certificates
from .metrics import load


def solve(row):
    # Five positions are available in both benchmarks. Omitted trailing zero
    # sessions never compete when six or more candidates have positive scores.
    masses = row["masses"]
    n = max(map(int, masses), default=-1) + 1
    histograms = [{int(r): v for r, v in masses.get(str(i), {}).items()} for i in range(n)]
    b = switch_boundary(histograms, 5)
    if (b is None) != row["stable"]:
        raise ValueError("certificate and switch test disagree")
    if b is None:
        return None
    if b.inside not in row["top"] or b.outside in row["top"]:
        raise ValueError("crossing endpoints disagree")
    return dict(numerator=b.fraction.numerator, denominator=b.fraction.denominator,
                attained=b.attained, cap=b.cap, inside=b.inside, outside=b.outside)


def evaluate(rows):
    for row in rows:
        start = perf_counter_ns()
        result = solve(row)
        yield dict(source=row["source"], id=row["id"], boundary=result, ns=perf_counter_ns()-start)


def verify(root, certs=None):
    rows = load(root / "boundaries.jsonl")
    if certs is None:
        certs = certificates.verify(root)
    for row, check in zip(rows, evaluate(certs), strict=True):
        check["ns"] = row["ns"]
        if check != row or row["ns"] < 0:
            raise ValueError(("bad boundary", row["id"]))
    return rows


def at(b, limit):
    if b is None:
        return False
    value = Fraction(b["numerator"], b["denominator"])
    return value < limit or value == limit and b["attained"]


def summarize(rows):
    result = {}
    for source in ("LongMemEval", "LoCoMo"):
        cases = [r["boundary"] for r in rows if r["source"] == source and r["boundary"]]
        result[source] = dict(unstable=len(cases),
                              attained=sum(b["attained"] for b in cases),
                              median=float(median(Fraction(b["numerator"], b["denominator"])
                                                  for b in cases)),
                              **{f"by_{n}pct": sum(at(b, Fraction(n, 100)) for b in cases)
                                 for n in (0, 1, 10, 25, 50, 100)})
    return result


if __name__ == "__main__":
    root = Path(sys.argv[1])
    certs = certificates.verify(root)
    if "--verify" not in sys.argv:
        with (root / "boundaries.jsonl").open("x", encoding="utf-8", newline="\n") as out:
            for row in evaluate(certs):
                print(json.dumps(row, separators=(",", ":")), file=out)
    print(json.dumps(summarize(verify(root, certs))))
