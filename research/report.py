"""Verify frozen evidence and regenerate tables without trusting printed scores."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean, median

from cognivm.evidence import Example, Query, Selection, measure
from .data import after_edit, sha, BUDGETS, SEEDS
from .experiment import METHODS


def reconstruct(row):
    n = len(row["goals"])
    samples = tuple(Example(file, size, mask) for file, (_, size, mask)
                    in zip(row["files"][n:], row["tests"], strict=True))
    return Query(tuple(row["sizes"]), samples, row["budget"])


def validate(folder):
    meta = json.loads((folder / "manifest.json").read_bytes())
    data = (folder / "raw.jsonl").read_bytes()
    if sha(data) != meta["sha256"]:
        raise ValueError("raw file SHA-256 mismatch")
    rows = [json.loads(line) for line in data.splitlines()]
    seen = set()
    for row in rows:
        q = reconstruct(row)
        key = row["source"], row["seed"], row["block"], q.budget
        if key in seen or list(row["results"]) != list(METHODS):
            raise ValueError(key)
        seen.add(key)
        items = [{"file": f} for f in row["files"]]
        changes = meta["sources"][row["source"]]["changes"]
        files = sorted({e.file for e in q.examples})
        target = row["results"]["full"]["score"]
        for name, r in row["results"].items():
            s = Selection(r["d"], r["t"])
            if list(measure(q, s)) != r["score"] or r["score"] > target:
                raise ValueError((key, name, "score"))
            if name in ("HiGHS", "enumerate", "named") and r["score"] != target:
                raise ValueError((key, name, "optimum"))
            if [measure(q, after_edit(q, s, items, [f]))[1] for f in files] != r["edit"]:
                raise ValueError((key, name, "file removals"))
            if (None if changes is None else measure(q, after_edit(q, s, items, changes))[1]) != r["next"]:
                raise ValueError((key, name, "held-out edits"))
    if len(rows) != meta["count"] or {r["source"] for r in rows} != set(meta["sources"]):
        raise ValueError("incomplete trace")
    return meta, rows


def tabulate(meta, rows):
    project = [r for r in rows if not meta["sources"][r["source"]]["external"]]
    external = [r for r in rows if meta["sources"][r["source"]]["external"]]
    lines = ["# Measured results", "", f"{len(rows)} queries, {len(project)} from CogniVM "
             f"and {len(external)} from the Go standard library. "
             "N = usable pairs now. W = minimum pairs surviving one test-file loss. "
             "Next = surviving pairs after actual file changes in the next project revision. "
             "Counts are summed over queries. W/T/L compares full against each row on W only.",
             "", "| Selector | Project W | Project N | Next | Go W | Go N | W/T/L (all) |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    def total(group, name, k):
        return sum(r["results"][name]["score"][k] for r in group)

    def wtl(group, name):
        delta = [r["results"]["full"]["score"][0] - r["results"][name]["score"][0] for r in group]
        return f"{sum(d > 0 for d in delta)}/{delta.count(0)}/{sum(d < 0 for d in delta)}"

    for name in METHODS:
        nxt = sum(r["results"][name]["next"] or 0 for r in project)
        lines.append(f"| {name} | {total(project,name,0)} | {total(project,name,1)} | {nxt} | "
                     f"{total(external,name,0)} | {total(external,name,1)} | {wtl(rows,name)} |")
    lines.extend(["", f"Requested pairs across project queries = {sum(len(r['goals']) for r in project)}. "
                  f"Next excludes the final snapshot and covers "
                  f"{sum(len(r['goals']) for r in project if r['results']['full']['next'] is not None)} "
                  f"requested pairs. External requests = {sum(len(r['goals']) for r in external)}.",
                  "", "## Cost across all queries", "",
                  "| Selector | p50 ms | p95 ms | mean bytes | mean cl100k tokens | mean states |",
                  "|---|---:|---:|---:|---:|---:|"])
    for name in METHODS:
        records = [r["results"][name] for r in rows]
        ms = sorted(r["ns"] / 1e6 for r in records)
        states = f"{mean(r['states'] for r in records):.1f}" if "states" in records[0] else "—"
        lines.append(f"| {name} | {median(ms):.3f} | {ms[math.ceil(.95 * len(ms)) - 1]:.3f} | "
                     f"{mean(-r['score'][2] for r in records):.1f} | "
                     f"{mean(r['tokens'] for r in records):.1f} | {states} |")
    lines.extend(["", "## Sensitivity of W", "",
                  "| Group | Queries | Full | Pair greedy | Nominal | Full vs greedy W/T/L |",
                  "|---|---:|---:|---:|---:|---:|"])
    for key, levels in (("budget", BUDGETS), ("seed", SEEDS), ("source", meta["sources"])):
        for level in levels:
            group = [r for r in rows if r[key] == level]
            lines.append(f"| {key} {str(level)[:8]} | {len(group)} | {total(group,'full',0)} | "
                         f"{total(group,'Pair greedy',0)} | {total(group,'nominal',0)} | "
                         f"{wtl(group,'Pair greedy')} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    text = tabulate(*validate(args.output))
    (args.output / "TABLES.md").write_text(text, encoding="utf-8")
    print(text)
