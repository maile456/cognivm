"""Metrics from integer session positions. No gold data reaches a ranker."""
import json
import math
from pathlib import Path
from statistics import mean, median

from .protocol import all_at, split
from .run import METHODS


def load(path):
    return [json.loads(s) for s in Path(path).read_bytes().splitlines()]


def read(root, dense=True):
    rows = load(root / "main.jsonl")
    if len(rows) != 470 or len({row["id"] for row in rows}) != 470:
        raise ValueError("incomplete or duplicate trace")
    if dense:
        for row, d in zip(rows, load(root / "dense.jsonl"), strict=True):
            if d.pop("id") != row["id"]:
                raise ValueError("misaligned dense ranks")
            row["results"]["MiniLM"] = d
    for row in rows:
        n = len(row["sizes"])
        if (split(row["id"]) != row["split"] or not row["gold"] or row["id"].endswith("_abs")
                or not set(row["gold"] + row["tagged"]) <= set(range(n))
                or min(row["sizes"]) <= 0):
            raise ValueError("bad question")
        if tuple(row["results"]) != METHODS + (("MiniLM",) if dense else ()):
            raise ValueError("missing method")
        for method, record in row["results"].items():
            if (sorted(record["rank"]) != list(range(n)) or
                    min(record["build_ns"], record["query_ns"]) < 0):
                raise ValueError((row["id"], method))
    return rows


def admit(rank, sizes, budget):
    chosen = []
    for i in rank:
        if sizes[i] <= budget:
            chosen.append(i)
            budget -= sizes[i]
    return chosen


def test_pair(rows, alternate, name="Witness", k=5):
    wins = losses = 0
    for r in rows:
        a, b = [all_at(r["results"][m]["rank"], r["gold"], k) for m in (name, alternate)]
        wins += int(a and not b)
        losses += int(b and not a)
    n = wins + losses
    p = min(1., 2 * sum(math.comb(n, i) for i in range(min(wins, losses)+1)) / 2**n)
    return dict(wins=wins, ties=len(rows)-n, losses=losses, p=p)


def stats(rows, name):
    rankings = [r["results"][name]["rank"] for r in rows]
    pairs = list(zip(rows, rankings, strict=True))
    out = {f"all{k}": sum(all_at(a, r["gold"], k) for r, a in pairs) for k in (1, 3, 5, 10)}
    out["any5"] = sum(bool(set(r["gold"]) & set(a[:5])) for r, a in pairs)
    out["tag5"] = sum(all_at(a, r["tagged"], 5) for r, a in pairs if r["tagged"])
    for budget in (8192, 16384):
        out[f"b{budget}"] = sum(set(r["gold"]) <= set(admit(a, r["sizes"], budget)) for r, a in pairs)
    out["tokens"] = mean(sum(r["sizes"][i] for i in a[:5]) for r, a in pairs)
    for k in ("build", "query"):
        times = sorted(r["results"][name][k + "_ns"]/1e6 for r in rows)
        out[k] = median(times)
        out[k+"95"] = times[math.ceil(len(times)*.95)-1]
    return out


if __name__ == "__main__":
    import sys
    rows = read(Path(sys.argv[1]), "--lexical" not in sys.argv)
    held = [r for r in rows if r["split"] == "held"]
    print("all", len(rows), "held", len(held), "tagged", sum(bool(r["tagged"]) for r in rows))
    for method in rows[0]["results"]:
        s = stats(held, method)
        print(method, s["all5"], s["b8192"], test_pair(held, method))
