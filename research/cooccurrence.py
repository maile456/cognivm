"""Sensitivity to goal sets taken from real test bodies rather than shuffled blocks."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from cognivm.evidence import Selection, measure, pack
from .controls import greedy, highs
from .data import BUDGETS, EXTERNAL, make_query, snapshots
from .report import reconstruct, validate


def groups(snapshot):
    """All distinct within-snapshot goal sets of size 2..6. No truncation."""
    sources = {}
    for test in snapshot["tests"]:
        goals = tuple(sorted(set(test["calls"])))
        if 2 <= len(goals) <= 6:
            sources.setdefault(goals, []).append(test["id"])
    return sorted(sources.items())


def cases(snapshot):
    for goals, witnesses in groups(snapshot):
        for held_out in (False, True):
            corpus = snapshot
            if held_out:
                # Remove every test that supplied this exact goal set. Keep
                # the denominator even if a definition now has no examples.
                corpus = dict(snapshot, tests=[t for t in snapshot["tests"] if t["id"] not in witnesses])
            template, items, _ = make_query(corpus, goals, BUDGETS[0])
            for budget in BUDGETS:
                q = replace(template, budget=budget)
                results = {}
                for name, s in (("greedy", greedy(q)), ("nominal", pack(q, variant="nominal")),
                                ("full", pack(q)), ("highs", highs(q))):
                    results[name] = dict(d=s.definitions, t=s.examples, score=measure(q, s))
                yield dict(source=snapshot["source"], goals=goals, witnesses=witnesses,
                           held_out=held_out, budget=budget, files=[item["file"] for item in items],
                           sizes=q.definitions, tests=[[x["id"], t.size, t.calls]
                           for t, x in zip(q.examples, items[len(goals):], strict=True)], results=results)


def report(rows):
    keys = set()
    by_group = {}
    for row in rows:
        q = reconstruct(row)
        key = row["source"], tuple(row["goals"]), row["budget"], row["held_out"]
        if key in keys or len(row["goals"]) not in range(2, 7) or not row["witnesses"]:
            raise ValueError("duplicate or invalid query")
        keys.add(key)
        witness_hits = set(row["witnesses"]) & {t[0] for t in row["tests"]}
        expected = set() if row["held_out"] else set(row["witnesses"])
        if witness_hits != expected:
            raise ValueError("invalid source exclusion")
        scores = {}
        for method, result in row["results"].items():
            score = measure(q, Selection(result["d"], result["t"]))
            if tuple(result["score"]) != score:
                raise ValueError("score mismatch")
            scores[method] = score
        if scores["full"] != scores["highs"] or scores["full"] != max(scores.values()):
            raise ValueError("objective mismatch")
        group = ("Go" if row["source"] in EXTERNAL else "CogniVM",
                 "held out" if row["held_out"] else "present")
        summary = by_group.setdefault(group, [0] * 9)
        counts = [1, len(q.definitions), scores["greedy"][0], scores["nominal"][0],
                  scores["full"][0], scores["full"][1], scores["nominal"][1],
                  int(scores["greedy"][0] < scores["full"][0]), int(not q.examples)]
        for i, value in enumerate(counts):
            summary[i] += value
    for source, goals, _, _ in keys:
        if not all((source, goals, budget, held_out) in keys
                   for budget in BUDGETS for held_out in (False, True)):
            raise ValueError("missing paired query")
    table = ["# Co-occurring API sensitivity", "",
             "Post hoc comparison. W is the guaranteed count after one test file expires. "
             "N counts pairs before the edit. Wins compare full to greedy on W. "
             "Empty counts queries with no matching test after exclusion.", "",
             "| Corpus | Source tests | Queries | Goals | Greedy W | Nominal W | Full W | Full N | Nominal N | Wins | Empty |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for group, stats in sorted(by_group.items()):
        table.append("| " + " | ".join([*group, *map(str, stats)]) + " |")
    return "\n".join(table) + "\n"


def save(dest, meta, corpus):
    with (dest / "cooccurrence.jsonl").open("x", encoding="utf-8", newline="\n") as f:
        for snapshot in corpus:
            if snapshot["raw_sha256"] != meta["sources"][snapshot["source"]]["raw_sha256"]:
                raise ValueError("candidate source mismatch")
            for query in cases(snapshot):
                print(json.dumps(query, separators=(",", ":")), file=f)
    table = check(dest, compare=False)
    (dest / "COOCCURRENCE.md").write_text(table, encoding="utf-8")
    print(table)


def check(dest, compare=True):
    path = dest / "cooccurrence.jsonl"
    text = report(json.loads(row) for row in path.read_bytes().splitlines())
    if compare and text != (dest / "COOCCURRENCE.md").read_text(encoding="utf-8"):
        raise ValueError("co-occurrence table drift")
    return text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        print(check(args.dest))
    else:
        manifest, _ = validate(args.dest)
        save(args.dest, manifest, snapshots())
