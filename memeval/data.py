"""Official LongMemEval-S (cleaned) download and streaming data checks.

Reference: https://github.com/xiaowu0162/LongMemEval
Dataset card: https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned
Author-released data, MIT as indicated on the dataset card.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
import tempfile
import urllib.request

REVISION = "98d7416c24c778c2fee6e6f3006e7a073259d48f"
SHA256 = "d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"
SIZE = 277383467
FILENAME = "longmemeval_s_cleaned.json"
DEFAULT = Path(__file__).resolve().parents[1] / "build" / "datasets" / FILENAME
ROOT = "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve"


def verify(path=DEFAULT):
    path = Path(path)
    if path.stat().st_size != SIZE:
        raise ValueError(f"wrong LongMemEval-S size at {path} (expected {SIZE})")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError(f"wrong LongMemEval-S digest at {path}")
    return path


def iter_rows(path=DEFAULT):
    """Yield original row dictionaries, keeping only a chunk and one row.

    Verify input once via ensure() or verify() before consuming the stream.
    Never expose answer_session_ids, has_answer, or annotated session IDs
    (e.g. answer_*) to models, selectors, or token budgets.
    """
    with Path(path).open(encoding="utf-8-sig") as src:
        decoder = json.JSONDecoder()
        size = 1 << 20
        buf = ""

        def more():
            nonlocal buf
            block = src.read(size)
            buf += block
            return bool(block)

        def peek():
            nonlocal buf
            while not (buf := buf.lstrip()):
                if not more():
                    return ""
            return buf[0]

        if peek() != "[":
            raise ValueError("expected LongMemEval JSON array")
        buf = buf[1:]
        first = True
        while peek() != "]":
            if not first:
                if peek() != ",":
                    raise ValueError("expected comma or end of array")
                buf = buf[1:]
            if peek() != "{":
                raise ValueError("expected LongMemEval object")
            while True:
                try:
                    row, used = decoder.raw_decode(buf)
                    break
                except json.JSONDecodeError:
                    if not more():
                        raise
            first = False
            buf = buf[used:]
            yield row
        buf = buf[1:]
        if peek():
            raise ValueError("trailing data")


def audit(path=DEFAULT):
    totals, ids, by_type = Counter(), set(), Counter()
    for row in iter_rows(verify(path)):
        qid = row["question_id"]
        sessions = row["haystack_sessions"]
        labels = row["haystack_session_ids"]
        if qid in ids or not (len(sessions) == len(labels) == len(row["haystack_dates"])):
            raise ValueError("duplicate question or misaligned sessions")
        if not all(k in row for k in ("question", "answer", "question_date")):
            raise ValueError("missing QA field")
        ids.add(qid)
        by_type[row["question_type"]] += 1
        totals["abstention"] += qid.endswith("_abs")
        totals["sessions"] += len(sessions)
        totals["turns"] += sum(map(len, sessions))
        totals["duplicate_session_ids"] += len(labels) - len(set(labels))
        gold = set(row["answer_session_ids"])
        evidence = {key for key, session in zip(labels, sessions)
                    if any(turn.get("has_answer") for turn in session)}
        totals["gold_sessions"] += len(gold)
        totals["missing_gold_ids"] += len(gold - set(labels))
        totals["duplicated_gold_ids"] += sum(labels.count(i) > 1 for i in gold)
        totals["empty_gold"] += not gold
        totals["tag_session_differences"] += gold != evidence
    if len(ids) != 500:
        raise ValueError("expected 500 questions")
    return dict(dataset=FILENAME, revision=REVISION, sha256=SHA256, size=SIZE,
                questions=len(ids), by_type=by_type, **totals)


def ensure(path=DEFAULT):
    """Reuse a verified cache or download from the author's repository."""
    path = Path(path)
    if path.exists():
        return verify(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
        part = Path(scratch) / FILENAME
        url = f"{ROOT}/{REVISION}/{FILENAME}"
        with urllib.request.urlopen(url, timeout=180) as src, part.open("xb") as out:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                if out.tell() + len(chunk) > SIZE:
                    raise ValueError("download exceeds expected size")
                out.write(chunk)
        verify(part)
        part.rename(path)
    return path


if __name__ == "__main__":
    print(json.dumps(audit(ensure()), sort_keys=True))
