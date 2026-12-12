"""Nine-fragment bounded check of the single-budget and reusable selectors."""
import argparse
import hashlib
import json
from pathlib import Path
import time

from cognivm.evidence import Example, Query, measure
from cognivm.curve import compile_curve
from .certify import batch, now, partitions

ROOT = Path("research/records")
SIZES = (1, 2, 3, 4, 5, 6)


def fingerprint(paths):
    return hashlib.sha256(b"".join(Path(p).read_bytes().replace(b"\r\n", b"\n")
                                   for p in paths)).hexdigest()


def source_id():
    return fingerprint(["research/certify.py", "cognivm/evidence.py"])


def curve_id():
    return fingerprint(["research/finite.py", "cognivm/curve.py", "cognivm/evidence.py"])


def chunks(m):
    n = 9 - m
    shapes = list(partitions(n, n))
    size = ((1 << m) - 1) ** n
    for low in range(0, size, 1000):
        for shape in shapes:
            yield shape, low, min(low + 1000, size)


def verify_curve(m, shape, start, stop):
    # Decode the incidence matrix by successive division, independent
    # of the exponent indexing in certify.batch. Compare all budgets.
    n = sum(shape)
    base = (1 << m) - 1
    domains = [str(k) for k, length in enumerate(shape) for _ in range(length)]
    defs = tuple(range(1, m + 1))
    maximum = sum(defs) + n * (n + 1) // 2
    digest = hashlib.sha256()
    breakpoints = 0
    for index in range(start, stop):
        masks = []
        for _ in range(n):
            index, digit = divmod(index, base)
            masks.append(digit + 1)
        examples = tuple(Example(f, j, mask)
                         for j, (f, mask) in enumerate(zip(domains, reversed(masks)), 1))
        q = Query(defs, examples, maximum)
        curve = compile_curve(q)
        breakpoints += len(curve.thresholds)
        if tuple(sorted(set(curve.thresholds))) != curve.thresholds:
            raise ValueError("unordered breakpoints")
        for b in range(maximum + 1):
            optimum = measure(q, curve.at(b))
            if -optimum[2] > b:
                raise ValueError("curve exceeds budget")
            digest.update(bytes((optimum[0], optimum[1], -optimum[2])))
    return digest.hexdigest(), breakpoints


def load(path, m, target):
    found = {}
    if not path.exists():
        return found
    expected = set(chunks(m))
    for line in path.read_bytes().splitlines():
        row = json.loads(line)
        key = tuple(row["shape"]), row["begin"], row["end"]
        if (row["code"] != target or row["defs"] != m or row["tests"] != 9 - m or
                key not in expected or key in found or row["graphs"] != key[2] - key[1]):
            raise ValueError(("wrong source, range or duplicate", key))
        if "guarantee_histogram" in row:
            n = 9 - m
            cost = (m * (m + 1) + n * (n + 1)) // 2
            if row["budgets"] != cost + 1 or sum(row["guarantee_histogram"]) != row["graphs"] * (cost + 1):
                raise ValueError(("invalid histogram", key))
        found[key] = row
    return found


def save(path, m, key, row, code, begin, cpu):
    row.update(defs=m, tests=9-m, shape=key[0], begin=key[1], end=key[2],
               graphs=key[2] - key[1], started=begin, ended=now(), code=code,
               shard=1000, cpu_s=round(time.process_time() - cpu, 3))
    with path.open("a", encoding="utf-8", newline="\n") as out:
        print(json.dumps(row), file=out)


def check(root, m, *, run=False, limit=None, complete=False):
    name = f"{m}x{9-m}.jsonl"
    raw_path = root / ("finite-" + name)
    curve_path = root / ("curve-" + name)
    sid, cid = source_id(), curve_id()
    raw = load(raw_path, m, sid)
    curves = load(curve_path, m, cid)
    if curves.keys() - raw.keys():
        raise ValueError("missing oracle data")
    todo = list(chunks(m))
    new = 0
    for key in todo:
        if key not in curves and run and (limit is None or new < limit):
            if key not in raw:
                begin, cpu = now(), time.process_time()
                raw[key] = batch(m, *key)
                save(raw_path, m, key, raw[key], sid, begin, cpu)
            begin, cpu = now(), time.process_time()
            digest, count = verify_curve(m, *key)
            if digest != raw[key]["sha256"]:
                raise ValueError(("curve disagreement", m, key))
            curves[key] = dict(sha256=digest, breakpoints=count)
            save(curve_path, m, key, curves[key], cid, begin, cpu)
            new += 1
        if key in curves and curves[key]["sha256"] != raw[key]["sha256"]:
            raise ValueError(("digest mismatch", m, key))
    if complete and len(curves) != len(todo):
        raise ValueError("incomplete")
    return dict(defs=m, tests=9-m, shards=len(todo), checked=len(raw), curve=len(curves),
                graphs=sum(r["graphs"] for r in raw.values()),
                decisions=sum(r["graphs"] * r["budgets"] for r in raw.values()),
                breakpoints=sum(r["breakpoints"] for r in curves.values()),
                cpu_s=round(sum(r["cpu_s"] for data in (raw, curves) for r in data.values()), 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--defs", type=int, choices=SIZES, nargs="+", default=SIZES)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--complete", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=True)
    for m in args.defs:
        print(json.dumps(check(args.root, m, run=args.run, limit=args.limit,
                               complete=args.complete)), flush=True)
