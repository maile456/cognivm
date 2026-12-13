"""Check every equality pattern of a short single-property history.

A restricted growth string names each new label by order of first use.
The two partitions (session, value) vary independently. For every history,
withdraw each distinct source individually and compare all q=1..4.
"""
from __future__ import annotations
import argparse
from datetime import datetime
from hashlib import sha256
import itertools
import json
from pathlib import Path
from time import process_time

from cognivm.preferences import PreferenceMemory


def patterns(n):
    def expand(row, largest):
        if len(row) == n:
            yield row
        else:
            for label in range(largest + 2):
                yield from expand(row + (str(label),), max(largest, label))
    return list(expand((), -1))


def oracle(events, source):
    answers = [None] * 4
    live = (e for e in events if e[0] != source)
    for v, group in itertools.groupby(live, key=lambda e: e[2]):
        support = len({e[0] for e in group})
        for t in range(min(4, support)):
            answers[t] = v
    return answers


def batch(labels, start, end):
    digest = sha256()
    withdrawals = changes = restored = created = 0
    for sessions in labels[start:end]:
        sources = sorted(set(sessions))
        for values in labels:
            events = [(s, "key", v) for s, v in zip(sessions, values)]
            old = oracle(events, None)
            for source in sources:
                memory = PreferenceMemory(events)
                removed = memory.revoke(source)
                result = [memory.read("key", q) for q in range(1, 5)]
                expected = oracle(events, source)
                if removed != sessions.count(source) or expected != result:
                    raise ValueError((events, source, result, expected))
                if old[1] != result[1]:
                    changes += 1
                    if old[1] is None:
                        created += 1
                    elif result[1] is not None:
                        restored += 1
                withdrawals += 1
                digest.update(bytes(0 if v is None else 1 + int(v) for v in result))
    return dict(start=start, end=end, histories=(end-start)*len(labels),
                withdrawals=withdrawals, changes_q2=changes, created_q2=created,
                different_nonempty_q2=restored, digest=digest.hexdigest())


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def check(path, n, run=False, limit=None, start=0, end=None):
    labels = patterns(n)
    end = len(labels) if end is None else min(end, len(labels))
    sources = [Path(__file__), Path("cognivm/preferences.py")]
    code = sha256(b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in sources)).hexdigest()
    completed = {}
    ranges = {i: min(i+5, len(labels)) for i in range(0, len(labels), 5)}
    if path.exists():
        for line in path.read_bytes().splitlines():
            row = json.loads(line)
            i = row["start"]
            if (i in completed or ranges.get(i) != row["end"] or n != row["n"] or
                    row["code"] != code or row["histories"] != (ranges[i]-i)*len(labels) or
                    row["withdrawals"] != len(labels)*sum(len(set(s)) for s in labels[i:ranges[i]])):
                raise ValueError(("incompatible or duplicate range", i))
            completed[i] = row
    count = 0
    for i, upper in ranges.items():
        if not run or (limit is not None and count >= limit):
            break
        if i in completed or not start <= i < end:
            continue
        first, cpu = now(), process_time()
        row = batch(labels, i, upper)
        row.update(n=n, code=code, first=first, last=now(), cpu_s=round(process_time()-cpu, 4))
        with path.open("a", encoding="utf-8", newline="\n") as f:
            print(json.dumps(row), file=f)
        completed[i] = row
        count += 1
    keys = ("histories", "withdrawals", "changes_q2", "created_q2", "different_nonempty_q2", "cpu_s")
    report = {k: round(sum(r[k] for r in completed.values()), 4) for k in keys}
    return dict(n=n, total=len(ranges), completed=len(completed), **report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--length", type=int, choices=range(1, 9), required=True)
    p.add_argument("--run", action="store_true")
    p.add_argument("--complete", action="store_true")
    p.add_argument("--limit", type=int)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--end", type=int)
    args = p.parse_args()
    result = check(args.output, args.length, args.run, args.limit, args.start, args.end)
    print(json.dumps(result))
    if args.complete and result["total"] != result["completed"]:
        raise SystemExit("missing shards")
