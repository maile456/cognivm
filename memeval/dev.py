"""Development-only scoring. No held-out conversations leave the stream filter."""
import json
from pathlib import Path
import sys
from .protocol import inputs, labels, stream, all_at
from .methods import build, VARIANTS


def main(dest):
    # This historical run predates the shared-normalizer control in tune.py.
    methods = ("BM25", "TurnBM25", "Summary", *VARIANTS)
    success = {name: [0]*3 for name in methods}
    count = 0
    with dest.open("x", encoding="utf-8", newline="\n") as out:
        for row in stream("dev"):
            question, sessions = inputs(row)
            ranks = {name: build(sessions, name)(question) for name in methods}
            result = labels(row)
            result["ranks"] = ranks
            for name, ranking in ranks.items():
                for i, k in enumerate((1, 5, 10)):
                    success[name][i] += all_at(ranking, result["gold"], k)
            print(json.dumps(result, separators=(",", ":")), file=out)
            count += 1
    print(json.dumps(dict(dev=count, all_at_1_5_10=success)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
