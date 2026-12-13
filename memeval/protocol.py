"""Labels are accessed here for scoring only."""
from hashlib import sha256
from .data import iter_rows, ensure


def split(qid):
    return "dev" if int(sha256(qid.encode()).hexdigest(), 16) % 5 == 0 else "held"


def inputs(row):
    return (row["question"], [[str(t["content"]) for t in s if t["role"] == "user"]
                              for s in row["haystack_sessions"]])


def stream(scope="all"):
    for row in iter_rows(ensure()):
        qid = row["question_id"]
        if qid.endswith("_abs") or (scope != "all" and split(qid) != scope):
            continue
        yield row


def labels(row):
    target = set(row["answer_session_ids"])
    gold, tagged = [], []
    for i, (key, s) in enumerate(zip(row["haystack_session_ids"], row["haystack_sessions"], strict=True)):
        if key in target:
            gold.append(i)
        if "answer" in key and any(t.get("has_answer") and t["role"] == "user" for t in s):
            tagged.append(i)
    if len(gold) != len(target) or not gold:
        raise ValueError("ambiguous or absent evidence")
    return dict(id=row["question_id"], group=row["question_type"], split=split(row["question_id"]),
                gold=gold, tagged=tagged)


def all_at(order, gold, k):
    return set(gold) <= set(order[:k])
