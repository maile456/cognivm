"""Retrospective gold-coverage bounds for the frozen cue distributions.

No labels enter retrieval. Per-question oracle choices cannot be deployed.
"""
import json
from pathlib import Path
import sys

from . import certificates, locomo
from .metrics import read, load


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
    return {"cause": "unknown"}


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
