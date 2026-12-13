"""Cross-check every stored H directly from input turns without postings or DP."""
from collections import Counter
from itertools import combinations
import json
from math import prod
from pathlib import Path
import sys

from cognivm.recall import normalize
from . import data, locomo
from .metrics import load


def direct(text, sessions):
    words = set(normalize(text))
    df = Counter()
    for session in sessions:
        df.update(words & set().union(*session))
    chosen = sorted(df, key=lambda w: (df[w], w))[:16]
    n = len(sessions)
    seen, enumerated, widths = {}, 0, []
    for pos, turns in enumerate(sessions):
        counts = Counter()
        for turn in turns:
            terms = sorted(turn.intersection(chosen))
            widths.append(len(terms))
            for size in range(1, len(terms)+1):
                counts.update(combinations(terms, size))
        mass = Counter()
        for subset, r in counts.items():
            enumerated += 1
            mass[str(r)] += prod(2*(n-df[w])+1 if w in subset else 2*df[w]+1 for w in chosen)
        if mass:
            seen[str(pos)] = dict(mass)
    return seen, enumerated, max(widths, default=0)


def tokenize(sessions):
    return [[set(normalize(text)) for text in dict.fromkeys(turns)] for turns in sessions]


def source():
    for row in data.iter_rows(data.ensure()):
        if not row["question_id"].endswith("_abs"):
            texts = [[t["content"] for t in turns if t["role"] == "user"]
                     for turns in row["haystack_sessions"]]
            yield "LongMemEval", row["question_id"], row["question"], tokenize(texts)
    for i, sample in enumerate(locomo.corpus()):
        source = sample["conversation"]
        turns = [source[f"session_{j+1}"] for j in range(locomo.SESSIONS[i])]
        index = Counter(t["dia_id"] for session in turns for t in session)
        tokens = tokenize([[t["text"] for t in session] for session in turns])
        for j,qa in enumerate(sample["qa"]):
            refs = qa.get("evidence", [])
            if qa["category"] != 5 and refs and all(index[x] == 1 for x in refs):
                yield "LoCoMo", f"{i}-{j}", qa["question"], tokens


def verify(root):
    report = {}
    for case, (name, qid, q, sessions) in zip(load(root/"certificates.jsonl"), source(), strict=True):
        h, count, width = direct(q, sessions)
        if (name, qid, h) != (case["source"],case["id"],case["masses"]):
            raise ValueError(("direct enumeration mismatch", name, qid))
        summary = report.setdefault(name, dict(questions=0, sessions=0, nonempty=0, subsets=0, max_cues=0))
        summary["questions"] += 1
        summary["sessions"] += len(sessions)
        summary["nonempty"] += len(h)
        summary["subsets"] += count
        summary["max_cues"] = max(width, summary["max_cues"])
    return report


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]))))
