"""Small-reader diagnostic. Forced, right-truncated spans with reference token F1."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import string
import sys
from time import perf_counter_ns

from .metrics import read
from .protocol import stream
from .reader import Reader, names
from .run import serialize

PROBES = ("Chronological", "Summary", "BM25", "StemBM25", "MiniLM", "Witness")


def normalize(value):
    value = str(value).casefold().translate(str.maketrans("", "", string.punctuation))
    return re.sub(r"\b(a|an|the)\b", " ", value).split()


def score(answer, reference):
    pred = normalize(answer)
    gold = normalize(reference)
    hits = sum((Counter(pred) & Counter(gold)).values())
    total = len(pred)+len(gold)
    return dict(exact=int(pred == gold), hits=hits, total=total,
                f1=2*hits/total if total else 1.0,
                prediction_sha256=sha256(str(answer).encode()).hexdigest())


def probe(model, record, row):
    """Reuse one prediction for identical question and text windows."""
    if row["question_id"] != record["id"]:
        raise ValueError("reader input does not match ranked query")
    q = row["question"]
    blocks = [serialize(t) for t in row["haystack_sessions"]]
    documents = {}
    positions = {}
    for method in PROBES:
        order = (list(range(len(blocks))) if method == "Chronological"
                 else record["results"][method]["rank"][:5])
        # A reader always truncates beyond 384 WordPieces. Bound CPU tokenization
        # with an additional common character cap on the chronological prefix.
        text = "".join(blocks[i] for i in order)[:6000]
        positions[method] = documents.setdefault(text, len(documents))
    inputs = [(q, text) for text in documents]
    before = perf_counter_ns()
    answers = model.answers(inputs)
    elapsed = perf_counter_ns() - before
    evaluations = [score(prediction, row["answer"]) for prediction in answers]
    return dict(id=record["id"], distinct=len(inputs), inference_ns=elapsed,
                scores={method: evaluations[pos] for method, pos in positions.items()})


def run(root, name):
    records = read(root)
    model = Reader(name)
    with (root / (name + ".jsonl")).open("x", encoding="utf-8", newline="\n") as f:
        for i, (record, row) in enumerate(zip(records, stream(), strict=True), 1):
            print(json.dumps(probe(model, record, row), separators=(",", ":")), file=f, flush=True)
            if i % 50 == 0:
                print(name, i, flush=True)
    print(name, "complete", i)


if __name__ == "__main__":
    for name in sys.argv[2:] or names():
        run(Path(sys.argv[1]), name)
