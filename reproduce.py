"""Reproduce the paper tables from source or verify the checked-in trace."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
FROZEN = ROOT / "research/results"


def identity(row):
    return tuple(row[k] for k in ("source", "seed", "block"))


def verify(folder):
    from research import integrity
    from research import cooccurrence
    from cognivm.evidence import Selection, measure
    from research.profile import summary
    from research.paper import verify_tables
    from research.report import reconstruct, tabulate, validate
    from research.stress import describe, replay
    from research.successor import summarize
    integrity.verify(FROZEN)
    if folder != FROZEN:
        integrity.verify(folder)
    meta, rows = validate(folder)
    cooccurrence.check(folder)
    resolved = [json.loads(x) for x in (folder / "resolved.jsonl").read_bytes().splitlines()]
    expected = [r for r in rows if r["results"]["full"]["next"] is not None]
    for r, record in zip(expected, resolved, strict=True):
        if (identity(r) != identity(record) or r["budget"] != record["budget"] or
                {k: v["next"] for k, v in r["results"].items()} !=
                {k: v["next"] for k, v in record["results"].items()}):
            raise ValueError("successor trace mismatch")
    print(json.dumps(summarize(resolved)))
    table = tabulate(meta, rows)
    if table != (folder / "TABLES.md").read_text(encoding="utf-8"):
        raise ValueError("stale table")
    curves = [json.loads(x) for x in (folder / "curve.jsonl").read_bytes().splitlines()]
    stress = [json.loads(x) for x in (folder / "stress.jsonl").read_bytes().splitlines()]
    if len(curves) * len(meta["budgets"]) != len(rows) or len(stress) != len(rows):
        raise ValueError("unaligned logs")
    for index, row in enumerate(rows):
        group, entry = divmod(index, len(meta["budgets"]))
        c = curves[group]
        if identity(c) != identity(row) or row["budget"] != meta["budgets"][entry]:
            raise ValueError("curve inputs do not match")
        for k in ("single_masks", "batch_masks"):
            s = Selection(*c[k][entry])
            if list(measure(reconstruct(row), s)) != row["results"]["HiGHS"]["score"]:
                raise ValueError("curve not optimal")
        if replay(row) != stress[index]:
            raise ValueError("stress trace mismatch")
    print(json.dumps(dict(rows=len(rows), curve=summary(curves), stress=describe(stress))))
    if folder == FROZEN:
        verify_tables(meta, rows)
    else:
        original, reference = validate(FROZEN)
        if (folder / "cooccurrence.jsonl").read_bytes() != (FROZEN / "cooccurrence.jsonl").read_bytes():
            raise ValueError("co-occurrence decisions differ")
        if (folder / "resolved.jsonl").read_bytes() != (FROZEN / "resolved.jsonl").read_bytes():
            raise ValueError("successor re-resolution mismatch")
        verify_tables(original, reference)
        if meta["sources"] != original["sources"]:
            raise ValueError("snapshot hash mismatch, check git and installed Go sources")
        for left, right in zip(rows, reference, strict=True):
            for item in (left, right):
                for result in item["results"].values():
                    result.pop("ns")
            if left != right:
                raise ValueError(("non-timing mismatch", identity(left), left["budget"]))
        print("All raw non-timing fields agree with the frozen run.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="replay only the frozen logs")
    parser.add_argument("--output", type=Path, help="fresh directory for rerun")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.verify:
        verify(FROZEN)
        return
    dest = args.output or ROOT / "build" / datetime.now().strftime("ae-%Y%m%d-%H%M%S")
    dest.mkdir(parents=True, exist_ok=False)
    python = [sys.executable, "-X", "utf8", "-m"]
    commands = [python + ["pytest", "-q"], ["go", "-C", "gateway", "test", "-count=1", "-v", "./..."],
                ["go", "-C", "research/extract", "test", "-count=1", "-v", "./..."],
                python + ["research.certify"]]
    commands += [python + ["research." + module, str(dest)]
                 for module in ("experiment", "profile", "stress", "report")]
    print("Output", dest, flush=True)
    for cmd in commands:
        start = datetime.now().astimezone().isoformat()
        print("Running", *cmd, flush=True)
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        with (dest / "commands.jsonl").open("a", encoding="utf-8") as f:
            print(json.dumps(dict(start=start, end=datetime.now().astimezone().isoformat(),
                                  argv=cmd, code=r.returncode,
                                  output=r.stdout.decode("utf-8", "replace"))), file=f)
        if r.returncode:
            print(r.stdout.decode("utf-8", "replace"))
            raise SystemExit(r.returncode)
    from research import integrity
    integrity.seal(dest)
    verify(dest)
    print("Verified", dest / "TABLES.md")


if __name__ == "__main__":
    main()
