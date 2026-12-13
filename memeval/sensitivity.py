"""Compare endpoint and retention grids to the entire shared concave family."""
from functools import lru_cache
import json
from pathlib import Path
import sys

from cognivm.recall import rank
from . import certificates, locomo
from .metrics import load, read
from .protocol import all_at


@lru_cache(maxsize=512)
def curve(percent, high):
    """Integer weights proportional to sum((1-p)^d for d in range(r))."""
    if not 0 <= percent <= 100:
        raise ValueError("percentage outside [0,100]")
    weights = [0]
    for d in range(high):
        weights.append(weights[-1] + (100-percent)**d * 100**(high-d-1))
    return weights


def compare(cert, row):
    masses = [(int(s), [(int(k), v) for k, v in h.items()])
              for s, h in cert["masses"].items()]
    high = max((r for _, hist in masses for r, _ in hist), default=0)
    target = set(cert["top"])
    changed = []
    for p in range(101):
        values = curve(p, high)
        scores = [0]*len(row["results"]["Witness"]["rank"])
        for i, hist in masses:
            scores[i] = sum(values[r]*v for r, v in hist)
        if set(rank(scores)[:5]) != target:
            changed.append(p)
    if 50 in changed or changed and cert["stable"]:
        raise ValueError("grid contradicts exact certificate")
    ok = all_at(cert["alternative"] or cert["top"], row["gold"], 5)
    return dict(id=cert["id"], source=cert["source"], changed=changed,
                stable=cert["stable"], original=cert["success"], first_cap_hit=ok)


def generate(root, certs=None):
    if certs is None:
        certs = certificates.verify(root)
    rows = read(root) + [r for r in locomo.verify(root/"locomo.jsonl") if not r["excluded"]]
    for cert, row in zip(certs, rows, strict=True):
        yield compare(cert, row)


def summary(rows):
    output = {}
    for name in ("LongMemEval", "LoCoMo"):
        data = [r for r in rows if r["source"] == name]
        output[name] = dict(n=len(data), endpoints=sum(bool({0, 100} & set(r["changed"])) for r in data),
                            grid11=sum(any(p % 10 == 0 for p in r["changed"]) for r in data),
                            grid101=sum(bool(r["changed"]) for r in data),
                            full=sum(not r["stable"] for r in data),
                            gain=sum(not r["original"] and r["first_cap_hit"] for r in data),
                            loss=sum(r["original"] and not r["first_cap_hit"] for r in data))
    return output


def verify(root, certs=None):
    saved = load(root / "sensitivity.jsonl")
    for row, item in zip(saved, generate(root, certs), strict=True):
        if row != item:
            raise ValueError(("grid mismatch", row["id"]))
    return saved


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    if "--verify" not in sys.argv:
        with (dest/"sensitivity.jsonl").open("x", encoding="utf-8", newline="\n") as f:
            for item in generate(dest):
                print(json.dumps(item, separators=(",", ":")), file=f)
    print(json.dumps(summary(verify(dest))))
