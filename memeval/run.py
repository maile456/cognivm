"""Measure ranking and token costs on the frozen LongMemEval-S corpus."""
import json
from pathlib import Path
import random
import sys
from time import perf_counter_ns

from .methods import LEXICAL, FINAL, build
from .protocol import inputs, labels, stream

METHODS = (*LEXICAL, "v0", *FINAL)
SEED = 811


def serialize(turns):
    return "\n".join(t["role"] + ": " + t["content"] for t in turns) + "\n\n"


def run(path):
    import tiktoken
    tokenizer = tiktoken.get_encoding("cl100k_base")
    rng = random.Random(SEED)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        for i, row in enumerate(stream(), 1):
            q, sessions = inputs(row)
            results = {}
            methods = list(METHODS)
            rng.shuffle(methods)
            for name in methods:
                start = perf_counter_ns()
                order = build(sessions, name)
                ready = perf_counter_ns()
                ranking = order(q)
                end = perf_counter_ns()
                results[name] = dict(rank=ranking, build_ns=ready-start, query_ns=end-ready)
                del order
            start = perf_counter_ns()
            blocks = [serialize(s) for s in row["haystack_sessions"]]
            serial_ns = perf_counter_ns() - start
            sizes = [len(tokenizer.encode_ordinary(block)) for block in blocks]
            record = dict(**labels(row), sizes=sizes, full_serial_ns=serial_ns,
                          results={k: results[k] for k in METHODS})
            print(json.dumps(record, separators=(",", ":")), file=out, flush=True)
            if i % 50 == 0:
                print(i, flush=True)
    if i != 470:
        raise ValueError(i)
    print("scored", i, "queries")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
