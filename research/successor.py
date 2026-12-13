"""Check surviving direct edges against a freshly type-checked successor."""
import json
from pathlib import Path
import sys

from cognivm.evidence import Selection, indices
from .data import after_edit, snapshots
from .report import reconstruct, validate


def direct_edges(snapshot):
    defs = {(d["id"], d["file"]) for d in snapshot["defs"]}
    tests = {(t["id"], t["file"]): set(t["calls"]) for t in snapshot["tests"]}
    return defs, tests


def audit(row, changed, successor):
    defs, tests = successor
    q = reconstruct(row)
    m = len(q.definitions)
    files = [{"file": f} for f in row["files"]]
    test_ids = [t[0] for t in row["tests"]]
    output = {}
    for name, record in row["results"].items():
        kept = after_edit(q, Selection(record["d"], record["t"]), files, changed)
        old, new, removed = set(), set(), []
        for i in indices(kept.definitions):
            symbol = row["goals"][i]
            for j in indices(kept.examples):
                if not q.examples[j].calls & (1 << i):
                    continue
                old.add(i)
                if ((symbol, files[i]["file"]) in defs and
                        symbol in tests.get((test_ids[j], files[m + j]["file"]), ())):
                    new.add(i)
                else:
                    removed.append([i, j])
        if len(old) != record["next"]:
            raise ValueError("inconsistent Next score")
        output[name] = dict(next=len(old), resolved=len(new), lost=removed)
    return output


def summarize(log):
    totals = {}
    for r in log:
        for name, result in r["results"].items():
            t = totals.setdefault(name, dict(next=0, resolved=0, lost_edges=0))
            t["next"] += result["next"]
            t["resolved"] += result["resolved"]
            t["lost_edges"] += len(result["lost"])
    return dict(transitions=len({r["source"] for r in log}), cases=len(log), totals=totals)


def run(rows, meta, corpus):
    """Consume consecutive snapshots. No successor data enters selection."""
    previous = None
    for snapshot in corpus:
        source = snapshot["source"]
        if snapshot["raw_sha256"] != meta["sources"][source]["raw_sha256"]:
            raise ValueError("unmatched snapshot")
        if snapshot["external"]:
            continue
        if previous:
            edges = direct_edges(snapshot)
            for row in rows:
                if row["source"] == previous["source"]:
                    record = {k: row[k] for k in ("source", "seed", "block", "budget")}
                    record["successor"] = source
                    record["results"] = audit(row, previous["changes"], edges)
                    yield record
        previous = snapshot


def save(folder, rows, meta, corpus):
    log = list(run(rows, meta, corpus))
    if len(log) != sum(meta["sources"][r["source"]]["changes"] is not None for r in rows):
        raise ValueError("missing transitions")
    with (folder / "resolved.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for entry in log:
            print(json.dumps(entry, separators=(",", ":")), file=f)
    print(json.dumps(summarize(log)))


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    manifest, data = validate(dest)
    save(dest, data, manifest, snapshots())
