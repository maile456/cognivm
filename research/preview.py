"""Build an offline evidence pack for a read-only Go package snapshot."""
import argparse
import json
from pathlib import Path
import sys

from cognivm.curve import compile_curve
from cognivm.evidence import measure
from .data import after_edit, make_query, read, selected, sha


def preview(snapshot, goals, budget, drop=None):
    if not 1 <= len(goals) <= 6 or len(set(goals)) != len(goals):
        raise ValueError("choose 1 to 6 distinct definition IDs")
    if not set(goals) <= {item["id"] for item in snapshot["defs"]}:
        raise ValueError("unknown definition ID")
    if drop and drop not in {item["file"] for item in snapshot["tests"]}:
        raise ValueError("choose a test file from the snapshot")
    q, items, text = make_query(snapshot, goals, budget)
    pack = compile_curve(q).at(budget)
    worst, nominal, cost = measure(q, pack)
    remaining = after_edit(q, pack, items, [drop]) if drop else pack
    _, survived, final_cost = measure(q, remaining)
    chosen = selected(q, remaining)
    wire = "".join(text[i] for i in chosen).encode()
    if survived < worst or len(wire) != -final_cost:
        raise ValueError("pack validation failed")
    summary = dict(goals=goals, budget=budget, worst=worst, nominal=nominal, packed_bytes=-cost,
                   removed_file=drop, survived=survived, final_bytes=len(wire), sha256=sha(wire),
                   fragments=[items[i]["id"] for i in chosen])
    return summary, wire


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("package", type=Path)
    p.add_argument("symbol", nargs="+")
    p.add_argument("--budget", type=int, default=16384)
    p.add_argument("--drop-test-file", help="simulate deletion after selection, without reread")
    p.add_argument("--save", type=Path, help="new local path for raw source, no network calls")
    args = p.parse_args()
    data = read("go", "-C", "research/extract", "run", ".", args.package.resolve())
    try:
        info, wire = preview(json.loads(data), args.symbol, args.budget, args.drop_test_file)
    except ValueError as e:
        p.error(str(e))
    if args.save:
        with args.save.open("xb") as f:
            f.write(wire)
    print(json.dumps(info, indent=2), file=sys.stdout)


if __name__ == "__main__":
    main()
