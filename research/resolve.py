"""Re-solve the frozen graphs from the source archive without Git, Go or BPE."""
from argparse import ArgumentParser
import json
from pathlib import Path

from cognivm.evidence import measure, pack
from .controls import greedy, highs
from .integrity import verify
from .report import reconstruct, validate


def solve(rows, *, milp=False):
    """Compare objective triples rather than tied fragment IDs."""
    checked = 0
    for row in rows:
        q = reconstruct(row)
        optimum = row["results"]["HiGHS"]["score"]
        methods = {"full": pack, "Pair greedy": greedy}
        if milp:
            methods["HiGHS"] = highs
        for name, choose in methods.items():
            score = list(measure(q, choose(q)))
            expected = row["results"][name]["score"]
            if score != expected or (name != "Pair greedy" and score != optimum):
                raise ValueError((row["source"], row["seed"], row["block"], q.budget, name))
        checked += 1
    return {"queries": checked, "full": checked, "greedy": checked, "milp": checked if milp else 0}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--milp", action="store_true", help="also run SciPy HiGHS on each graph")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent / "results"
    verify(folder)
    _, rows = validate(folder)
    print(json.dumps(solve(rows, milp=args.milp)))


if __name__ == "__main__":
    main()
