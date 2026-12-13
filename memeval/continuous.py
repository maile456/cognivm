"""Check what a retention parameter cannot explain, with integer arithmetic."""
import json
from math import comb, factorial
from pathlib import Path
import sys

from . import certificates, sensitivity
from .metrics import load


def bernstein(coefficients):
    """Power basis to Bernstein basis on [0,1], with the n! denominator cleared."""
    n = len(coefficients)-1
    return [sum(comb(k, i)*factorial(i)*factorial(n-i)*coefficients[i] for i in range(k+1))
            for k in range(n+1)]


def halves(b):
    """de Casteljau at 1/2. Each half has a common positive 2^n scaling."""
    left, right = [], []
    while b:
        left.append(b[0] << (len(b)-1))
        right.append(b[-1] << (len(b)-1))
        b = [x+y for x, y in zip(b, b[1:])]
    return left, right[::-1]


def depth(b, strict, limit=8):
    """Return a proof depth, or None for undetermined (never infer a flip)."""
    if not b or min(b[0], b[-1]) < int(strict):
        return None
    if min(b) >= 0:
        return 0
    if limit <= 0:
        return None
    children = [depth(h, strict, limit-1) for h in halves(b)]
    return None if None in children else 1+max(children)


def prove(cert):
    masses = {int(s): {int(r): w for r, w in h.items()} for s, h in cert["masses"].items()}
    high = max(max(h) for h in masses.values())
    # A grid-stable but cap-unstable question necessarily has >5 positive sessions.
    # Zero scores cannot displace any selected positive session at any p.
    if len(masses) <= 5 or not set(cert["top"]) <= masses.keys():
        raise ValueError("inconsistent positive support")
    tails = {s: [sum(w for r,w in h.items() if r>d) for d in range(high)]
             for s,h in masses.items()}
    counts = {}
    for i in cert["top"]:
        for j in masses.keys() - set(cert["top"]):
            coeffs = [a-b for a,b in zip(tails[i], tails[j], strict=True)]
            d = depth(bernstein(coeffs), strict=i<j)
            key = "unresolved" if d is None else str(d)
            counts[key] = counts.get(key, 0)+1
    return dict(source=cert["source"], id=cert["id"], depth_counts=counts)


def records(certs, grid):
    for c, g in zip(certs, grid, strict=True):
        if not c["stable"] and not g["changed"]:
            yield prove(c)


def verify(root, certs, grid):
    rows = load(root/"continuous.jsonl")
    if rows != list(records(certs, grid)):
        raise ValueError("polynomial proof mismatch")
    return rows


if __name__ == "__main__":
    root = Path(sys.argv[1])
    certs = certificates.verify(root)
    grid = sensitivity.verify(root, certs)
    if "--verify" not in sys.argv:
        with (root/"continuous.jsonl").open("x", encoding="utf-8", newline="\n") as out:
            for row in records(certs, grid):
                print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=out)
    print(json.dumps(verify(root, certs, grid)))
