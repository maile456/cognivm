"""Small prespecified development grid for the retained-witness variant."""
from collections import defaultdict
from itertools import product
import json
from pathlib import Path
import sys
from cognivm.recall import RecallIndex, rank
from .protocol import stream, inputs, labels, all_at
from .methods import build


def main(path):
    totals = defaultdict(lambda: [0, 0, 0])
    with path.open("x", encoding="utf-8", newline="\n") as out:
        for row in stream("dev"):
            q, sessions = inputs(row)
            ranks = {"StemBM25": build(sessions, "StemBM25")(q)}
            for stem in (True, False):
                idx = RecallIndex(sessions, stemming=stem, distinct=True)
                for alpha, p in product((.5, 1., 1.5), (.1, .5, 1.)):
                    scores = idx.scores(q, exponent=alpha, retention=p)
                    ranks[f"{stem}/{alpha}/{p}"] = rank(scores)
            info = labels(row)
            for key, order in ranks.items():
                for i, k in enumerate((1, 5, 10)):
                    totals[key][i] += all_at(order, info["gold"], k)
            print(json.dumps(dict(**info, ranks=ranks), separators=(",", ":")), file=out)
    # Primary All@5, then All@10 and All@1, then fixed iteration order.
    print(json.dumps(sorted(totals.items(), key=lambda t: (t[1][1], t[1][2], t[1][0]), reverse=True)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
