"""Retrospective gold-coverage bounds for the frozen cue distributions.

No labels enter retrieval. Per-question oracle choices cannot be deployed.
"""
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path
import sys

from . import certificates, locomo
from .metrics import read, load


def dual(a, b, allow_zero):
    """Strict separation, or weak separation when a tie defeats a gold item."""
    lo, hi = Fraction(0), Fraction(1)
    for x,y in zip(a, b, strict=True):
        if x > y:
            lo = max(lo, Fraction(-y, x-y))
        elif x < y:
            hi = min(hi, Fraction(y, y-x))
        elif x < 0 or x == 0 and not allow_zero:
            return None
    if lo < hi or allow_zero and lo == hi and 0 < lo < 1:
        return (lo+hi)/2
    return None


def joint(profiles, gold, k):
    """If all spare places are forced, two additional comparisons can conflict."""
    fixed, gaps = {}, {}
    for j, v in enumerate(profiles):
        if j in gold:
            continue
        for g in gold:
            diff = [a-b for a,b in zip(v, profiles[g], strict=True)]
            if min(diff) > 0 or min(diff) == 0 and j > g:
                fixed[j] = g
            elif max(diff) > 0 or max(diff) == 0 and j > g:
                gaps[j, g] = diff
    if len(fixed) > k-len(gold):
        return dict(cause="joint", fixed=[list(p) for p in fixed.items()])
    if len(fixed) == k-len(gold):
        remaining = [pair for pair in gaps if pair[0] not in fixed]
        for a,b in combinations(remaining, 2):
            t = dual(gaps[a], gaps[b], a[0] > a[1] or b[0] > b[1])
            if t:
                return dict(cause="joint", fixed=[list(p) for p in fixed.items()],
                            pairs=[list(a), list(b)], ratio=[t.numerator, t.denominator])
    return {"cause": "unknown"}


def examine(hists, gold, k=5):
    """A gold item beneath more than k-|gold| unavoidable distractors rules out All@k."""
    if k < 1 or not gold or not set(gold) <= set(range(len(hists))):
        raise ValueError("invalid coverage target")
    if len(gold) > k:
        return {"cause": "capacity"}
    high = max(1, max((max(h, default=0) for h in hists), default=0))
    profiles = [[sum(mass*min(r, cap) for r,mass in h.items()) for cap in range(1, high+1)]
                for h in hists]
    for g in gold:
        above = [j for j, v in enumerate(profiles) if j not in gold and
                 all((a, j) > (b, g) for a,b in zip(v, profiles[g], strict=True))]
        if len(above) > k-len(gold):
            return {"cause": "dominated", "gold": g, "ahead": above[:k-len(gold)+1]}
    for cap in range(high):
        top = sorted(range(len(hists)), key=lambda i: (profiles[i][cap], i), reverse=True)[:k]
        if set(gold) <= set(top):
            return {"cause": "recoverable", "cap": cap+1}
    return joint(profiles, gold, k)


def generate(root, certs):
    rows = read(root) + [r for r in locomo.verify(root/"locomo.jsonl") if not r["excluded"]]
    for r,c in zip(rows, certs, strict=True):
        if c["success"]:
            continue
        hists = [{int(a): b for a,b in c["masses"].get(str(i), {}).items()}
                 for i in range(len(r["results"]["Witness"]["rank"]))]
        test = examine(hists, r["gold"])
        yield dict(source=c["source"], id=c["id"], split=r.get("split"), **test)


def verify(root, certs=None):
    rows = load(root/"ceilings.jsonl")
    if rows != list(generate(root, certificates.verify(root) if certs is None else certs)):
        raise ValueError("coverage bound mismatch")
    return rows


def summarize(rows):
    from collections import Counter
    return {group: dict(Counter(r["cause"] for r in rows if r["source"] == group
                                or r["split"] == group))
            for group in ("LongMemEval", "held", "LoCoMo")}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    certs = certificates.verify(root)
    if "--verify" not in sys.argv:
        with (root/"ceilings.jsonl").open("x", encoding="utf-8", newline="\n") as out:
            for row in generate(root, certs):
                print(json.dumps(row, separators=(",", ":")), file=out)
    print(json.dumps(summarize(verify(root, certs))))
