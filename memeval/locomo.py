"""LoCoMo cross-corpus evaluation of the frozen session retrieval rules.

Dataset by Maharana et al., https://github.com/snap-research/locomo
CC BY-NC 4.0. Keep the source data in the ignored local dataset cache.
This measures text-only session evidence coverage, not the official QA score.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.request import urlopen

from .methods import FINAL, LEXICAL, build
from .protocol import all_at
from .run import METHODS


REVISION = "3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376"
URL = f"https://raw.githubusercontent.com/snap-research/locomo/{REVISION}/data/locomo10.json"
SHA256 = "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"
LABEL_SHA256 = "244a4c51167bf8f6fd3a32d35dc9f99bec3864bcbbc2072bfd1716552cfd77e7"
DEFAULT = Path(__file__).resolve().parents[1] / "build" / "datasets" / "locomo10.json"
COUNTS = (199, 105, 193, 260, 242, 158, 190, 239, 196, 204)
SESSIONS = (19, 19, 32, 29, 29, 28, 31, 30, 25, 30)
REASONS = ("category_5", "empty", "unresolved", "ambiguous")


def corpus(path=DEFAULT):
    path = Path(path)
    existing = path.exists()
    if existing:
        content = path.read_bytes()
    else:
        with urlopen(URL, timeout=90) as response:
            content = response.read(2805275)
    if sha256(content).hexdigest() != SHA256:
        raise ValueError("unexpected LoCoMo snapshot")
    if not existing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as dest:
            dest.write(content)
    return json.loads(content)


def project(conversation):
    """No speaker labels, dates, annotations, captions or multimedia."""
    keys = sorted((key for key in conversation if re.fullmatch(r"session_[0-9]+", key)),
                  key=lambda key: int(key.split("_")[1]))
    sessions, locations = [], defaultdict(list)
    for index, key in enumerate(keys):
        sessions.append([turn["text"] for turn in conversation[key]])
        for turn in conversation[key]:
            locations[turn["dia_id"]].append(index)
    return sessions, locations


def label(qa, locations):
    """Strict turn ID match. One unresolved pointer excludes the whole QA."""
    if qa["category"] == 5:
        return [], "category_5"
    pointers = qa.get("evidence")
    if not pointers:
        return [], "empty"
    if any(key not in locations for key in pointers):
        return [], "unresolved"
    if any(len(locations[key]) != 1 for key in pointers):
        return [], "ambiguous"
    return sorted({locations[key][0] for key in pointers}), None


def records(samples):
    if METHODS != (*LEXICAL, "v0", *FINAL):
        raise ValueError("retrieval method list changed")
    for sample, item in enumerate(samples):
        sessions, locations = project(item["conversation"])
        orders = {name: build(sessions, name) for name in METHODS}
        for question, qa in enumerate(item["qa"]):
            gold, reason = label(qa, locations)
            results = {} if reason else {
                name: {"rank": order(qa["question"])} for name, order in orders.items()}
            yield dict(sample=sample, question=question, category=qa["category"],
                       sessions=len(sessions), gold=gold, excluded=reason, results=results)


def run(path):
    samples = corpus()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as dest:
        for row in records(samples):
            print(json.dumps(row, separators=(",", ":")), file=dest)


def verify(path):
    """Check all indices, exclusion counts, gold positions and permutations offline."""
    rows = [json.loads(line) for line in Path(path).read_bytes().splitlines()]
    keys = ((d, i) for d, count in enumerate(COUNTS) for i in range(count))
    for row, (d, i) in zip(rows, keys, strict=True):
        if ((row["sample"], row["question"]) != (d, i) or row["sessions"] != SESSIONS[d]
                or row["category"] not in range(1, 6)):
            raise ValueError("misaligned queries")
        reason, gold, results = row["excluded"], row["gold"], row["results"]
        if (reason == "category_5") != (row["category"] == 5):
            raise ValueError("adversarial filter")
        if reason is not None:
            if reason not in REASONS or gold or results:
                raise ValueError("invalid exclusion")
            continue
        positions = list(range(SESSIONS[d]))
        if (not gold or sorted(set(gold)) != gold or not set(gold) <= set(positions)
                or tuple(results) != METHODS):
            raise ValueError("invalid labels or missing method")
        for result in results.values():
            if sorted(result["rank"]) != positions:
                raise ValueError("not a session permutation")
    if Counter(row["excluded"] for row in rows) != {
            None: 1527, "category_5": 446, "empty": 4, "unresolved": 9}:
        raise ValueError("unexpected evidence availability")
    fields = ("sample", "question", "category", "sessions", "gold", "excluded")
    labels = [[row[k] for k in fields] for row in rows]
    if sha256(json.dumps(labels, separators=(",", ":")).encode()).hexdigest() != LABEL_SHA256:
        raise ValueError("LoCoMo projection mismatch")
    return rows


def summary(rows):
    result = {"n": len(rows)}
    for method in METHODS:
        result[method] = {
            f"all{k}": sum(all_at(r["results"][method]["rank"], r["gold"], k) for r in rows)
            for k in (3, 5, 10)}
    return result


def report(rows):
    eligible = [row for row in rows if row["excluded"] is None]
    def groups(key):
        return {i: summary([r for r in eligible if r[key] == i])
                for i in sorted({r[key] for r in eligible})}
    excluded = Counter(row["excluded"] for row in rows)
    return dict(revision=REVISION, sha256=SHA256, total=len(rows),
                excluded={reason: excluded[reason] for reason in REASONS},
                all=summary(eligible), by_category=groups("category"),
                by_dialogue=groups("sample"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--verify", action="store_true", help="score saved ranks only")
    args = parser.parse_args()
    if not args.verify:
        run(args.path)
    print(json.dumps(report(verify(args.path)), sort_keys=True))
