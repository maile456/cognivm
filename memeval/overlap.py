"""Descriptive overlap between the public question-level development and held splits."""
from collections import defaultdict
from hashlib import sha256
import json

from .protocol import stream, split


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",",":")).encode()).digest()


def collect(row):
    yield "question", digest(" ".join(row["question"].casefold().split()))
    gold = set(row["answer_session_ids"])
    for key, session in zip(row["haystack_session_ids"],row["haystack_sessions"], strict=True):
        full = digest([(t["role"], t["content"]) for t in session])
        user = digest([t["content"] for t in session if t["role"] == "user"])
        yield "any_session", full
        yield "user_session", user
        if key in gold:
            yield "gold_session", full
            yield "gold_user_session", user


def summary(data, overlap_ids=None):
    buckets = {"dev": defaultdict(lambda: defaultdict(set)), "held": defaultdict(lambda: defaultdict(set))}
    for r in data:
        qid = r["question_id"]
        index = buckets[split(qid)]
        for field, code in collect(r):
            index[field][code].add(qid)
    output = {}
    for field, held in buckets["held"].items():
        other = "any_session" if field == "gold_session" else (
            "user_session" if field == "gold_user_session" else field)
        dev = buckets["dev"][other]
        shared = held.keys() & dev.keys()
        qids = {q for h in shared for q in held[h]}
        if overlap_ids is not None and field == "gold_session":
            overlap_ids.update(qids)
        output[field] = dict(held_unique=len(held), dev_field=other, dev_unique=len(dev),
                             shared=len(shared), held_questions=len(qids),
                             within_held_repeated=sum(len(ids)>1 for ids in held.values()))
    return output


def audit(root):
    from .metrics import read, load, stats, test_pair
    ids = set()
    counts = summary(stream(), ids)
    held = [r for r in read(root) if r["split"] == "held"]
    repair = {r["id"] for r in load(root/"ceilings.jsonl")
              if r["split"] == "held" and r["cause"] == "recoverable"}
    results = {}
    for state in (True, False):
        group = [r for r in held if (r["id"] in ids) == state]
        scores = {m: stats(group, m)["all5"] for m in ("BM25","StemBM25","MiniLM","Witness")}
        results["shared" if state else "no_gold_overlap"] = dict(
            n=len(group), all5=scores, pair=test_pair(group, "StemBM25"),
            ceiling=scores["Witness"] + sum(r["id"] in repair for r in group))
    return dict(summary=counts, results=results, shared_ids=sorted(ids))


if __name__ == "__main__":
    from .artifacts import PUBLISHED
    print(json.dumps(audit(PUBLISHED),sort_keys=True))
