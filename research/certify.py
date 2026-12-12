"""Optional finite model check, independent of the core results.

Enumerate all nonempty test call masks in lexicographic order for each
integer partition of the number of tests. Costs 1..n break symmetries.
One exhaustive truth table serves *all* integral budgets for a graph.
No sampling of budget thresholds. Each recorded shard is restartable.
"""
import argparse
import datetime
import hashlib
import itertools
import json
import math
from pathlib import Path
import time

from cognivm.evidence import Example, Query, pack, measure


def partitions(n, maximum):
    if n == 0:
        yield ()
    for k in range(min(n, maximum), 0, -1):
        for tail in partitions(n - k, k):
            yield (k,) + tail


def subsets(n):
    return [(sum(i + 1 for i in s), s)
            for k in range(n + 1) for s in itertools.combinations(range(n), k)]


def oracle(rows, defs, tests, domains, total):
    result = [(0, 0, 0)] * (total + 1)
    for test_cost, chosen in tests:
        by_file = {}
        for j in chosen:
            f = domains[j]
            by_file[f] = by_file.get(f, 0) | rows[j]
        after = []
        for lost in [None, *by_file]:
            survivors = 0
            for domain, symbols in by_file.items():
                if domain != lost:
                    survivors |= symbols
            after.append(survivors)
        for def_cost, selected in defs:
            mask = sum(1 << i for i in selected)
            cost = test_cost + def_cost
            hits = [(mask & s).bit_count() for s in after]
            result[cost] = max(result[cost], (min(hits), hits[0], -cost))
    for k in range(1, total + 1):
        result[k] = max(result[k], result[k - 1])
    return result


def batch(m, shape, start, stop):
    domains = [str(i) for i, k in enumerate(shape) for _ in range(k)]
    n = len(domains)
    costs = tuple(range(1, m + 1))
    total = sum(costs) + sum(range(1, n + 1))
    defs, tests = subsets(m), subsets(n)
    digest = hashlib.sha256()
    hist = [0] * (m + 1)
    base = (1 << m) - 1
    for index in range(start, stop):
        rows = tuple(1 + index // base ** j % base for j in reversed(range(n)))
        samples = tuple(Example(f, i + 1, rows[i]) for i, f in enumerate(domains))
        for budget, expected in enumerate(oracle(rows, defs, tests, domains, total)):
            q = Query(costs, samples, budget)
            s = pack(q)
            score = measure(q, s)
            if score != expected:
                raise AssertionError((index, q, s, score, expected))
            hist[score[0]] += 1
            digest.update(bytes((score[0], score[1], -score[2])))
    return dict(shape=shape, begin=start, end=stop, graphs=stop - start,
                budgets=total + 1, guarantee_histogram=hist, sha256=digest.hexdigest())


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--defs", type=int, default=3, choices=range(1, 6))
    parser.add_argument("--tests", type=int, default=3, choices=range(1, 7))
    parser.add_argument("--shard", type=int, default=1000)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--limit", type=int, help="maximum number of new shards")
    args = parser.parse_args()
    m, n = args.defs, args.tests
    if args.shard < 1:
        parser.error("invalid shard size")
    shapes = list(partitions(n, n))
    size = ((1 << m) - 1) ** n
    chunks = math.ceil(size / args.shard)
    sources = [Path(__file__), Path("cognivm/evidence.py")]
    fingerprint = hashlib.sha256(b"".join(p.read_bytes().replace(b"\r\n", b"\n")
                                          for p in sources)).hexdigest()
    done = set()
    if args.resume and args.resume.exists():
        for line in args.resume.read_text().splitlines():
            r = json.loads(line)
            if (r["defs"], r["tests"], r["shard"], r["code"]) != (m, n, args.shard, fingerprint):
                raise ValueError("incompatible checkpoint")
            done.add((tuple(r["shape"]), r["begin"]))
    completed = 0
    # Interleave domains. Bit-reversed order spreads early checks across masks.
    order = sorted(range(chunks), key=lambda i: f"{i:0{chunks.bit_length()}b}"[::-1])
    for slot, shape in itertools.product(order, shapes):
        start = slot * args.shard
        if (shape, start) in done:
            continue
        if args.limit is not None and completed >= args.limit:
            break
        started, cpu = now(), time.process_time()
        result = batch(m, shape, start, min(start + args.shard, size))
        result.update(started=started, ended=now(), cpu_s=round(time.process_time() - cpu, 3),
                      defs=m, tests=n, shard=args.shard, code=fingerprint)
        line = json.dumps(result)
        if args.resume:
            with args.resume.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        else:
            print(line, flush=True)
        completed += 1
    print(json.dumps(dict(previous=len(done), new=completed, total=chunks * len(shapes))))


if __name__ == "__main__":
    main()
